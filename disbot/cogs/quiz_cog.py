"""Quiz — ``!quiz`` / ``/quiz`` for everybody, ``!quizadmin`` / ``/quizadmin``
for staff.

This cog holds the commands and the list of group quizzes that are running.
A third job is the clock: it posts the quizzes that staff planned.
The rules are in :mod:`services.quiz`, the rows in :mod:`services.quiz_service`
and the screens in :mod:`views.quiz`.
"""

from __future__ import annotations

import asyncio
import logging

import discord
from discord import app_commands
from discord.ext import commands

from core.runtime import resources, tasks
from core.runtime.interaction_helpers import safe_defer, safe_followup
from core.runtime.permission_checks import app_perms_or_owner, perms_or_owner
from services import community_quiz_service, quiz_plan_service, quiz_service
from services.quiz import community, topics
from services.quiz.config import DEFAULT_LENGTH, QuizPolicy, load_policy
from services.quiz.levels import LEVELS, level_of
from services.quiz.match import MODES
from services.quiz_plan_service import Plan
from services.quiz_service import QuizError
from utils.discord_retry import DISCORD_ERRORS
from views.base import send_panel
from views.private_panel import launch_private
from views.quiz.admin import open_admin
from views.quiz.group import GroupQuiz, is_quiz_staff
from views.quiz.menu import (
    build_solo,
    community_choices,
    home_embed,
    open_home,
    start_group,
)
from views.quiz.pictures import picture_parts

logger = logging.getLogger("bot.cogs.quiz")

_CLOCK_SECONDS = 15


class QuizCog(commands.Cog):
    """Open the quiz menus and keep track of the quizzes that are running."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.quizzes: dict[int, GroupQuiz] = {}  # by channel id
        self._swept = False

    async def cog_load(self) -> None:
        from cogs.quiz.schemas import register_schemas

        register_schemas()
        # A reload while connected gets no new on_ready.
        if self.bot.is_ready():
            await self._wake_up()

    def cog_unload(self) -> None:
        tasks.cancel_by_prefix("quiz:")
        self.quizzes.clear()

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if not self._swept:
            await self._wake_up()

    async def _wake_up(self) -> None:
        self._swept = True
        await self._sweep()
        tasks.spawn("quiz:clock", self._clock())

    # ------------------------------------------------------- the planned quizzes

    async def _clock(self) -> None:
        while True:
            try:
                await self.start_due()
            except Exception:  # noqa: BLE001 — one bad moment must not stop the clock
                logger.exception("quiz: could not start the planned quizzes")
            await asyncio.sleep(_CLOCK_SECONDS)

    async def start_due(self) -> None:
        """Post the invitation of every planned quiz whose moment has come."""
        for plan in await quiz_plan_service.due():
            try:
                await self._start_planned(plan)
            except Exception:  # noqa: BLE001 — the other plans go on
                logger.exception("quiz: planned quiz %s broke off", plan.id)

    async def _start_planned(self, plan: Plan) -> None:
        late = quiz_plan_service.is_too_late(plan)
        guild = self.bot.get_guild(plan.guild_id)
        if not late and (guild is None or plan.channel_id in self.quizzes):
            return  # ask again soon: Discord is away, or a quiz is still going on
        if not await quiz_plan_service.claim(plan):
            return
        problem = ""
        if late:
            problem = "The bot was away, or another quiz took too long."
        elif guild is not None:
            channel = guild.get_channel_or_thread(plan.channel_id)
            try:
                if channel is None:
                    raise QuizError("The channel is gone, or I can't see it.")
                await start_group(
                    self,
                    guild,
                    channel,
                    resources.resolve_member(guild, plan.created_by) or guild.me,
                    topic=plan.topic,
                    mode=plan.mode,
                    length=plan.length,
                    level=level_of(plan.difficulty),
                    wait_seconds=plan.join_seconds,
                    planned=True,
                )
            except QuizError as exc:
                problem = str(exc)
        if problem:
            logger.info("quiz: planned quiz %s did not start: %s", plan.id, problem)
        await quiz_plan_service.note_problem(plan, problem)

    # --------------------------------------------------------------- the restart

    async def _sweep(self) -> None:
        """A quiz does not survive a restart: say so on its message."""
        try:
            cut_off = await quiz_service.cancel_cut_off()
        except Exception:  # noqa: BLE001 — old messages are not worth a failed boot
            logger.exception("quiz: could not clean up after the restart")
            return
        for row in cut_off:
            guild = self.bot.get_guild(row["guild_id"])
            channel = (
                guild.get_channel_or_thread(row["channel_id"] or 0) if guild else None
            )
            if row["message_id"] is None or not isinstance(
                channel,
                (discord.TextChannel, discord.Thread, discord.VoiceChannel),
            ):
                continue
            try:
                await channel.get_partial_message(row["message_id"]).edit(
                    content=None,
                    embed=discord.Embed(
                        title="🧠 Quiz",
                        description=(
                            "The bot restarted, so this quiz stopped. Nothing was "
                            "counted. Start a new one with `!quiz`."
                        ),
                        color=discord.Color.dark_grey(),
                    ),
                    view=None,
                    attachments=[],
                )
            except DISCORD_ERRORS as exc:
                logger.info("quiz: message of #%s not updated: %s", row["id"], exc)

    # ---------------------------------------------------- what the views ask

    async def policy(self, guild_id: int) -> QuizPolicy:
        return await load_policy(guild_id)

    async def may_host(
        self,
        user: discord.abc.User,
        guild_id: int,
    ) -> bool:
        """Whether this member may start a quiz for the whole channel."""
        return is_quiz_staff(user) or (await self.policy(guild_id)).members_can_host

    async def build_help_menu_view(
        self,
        interaction: discord.Interaction,
    ) -> tuple[discord.Embed, discord.ui.View]:
        """Help-menu direct-navigation hook (returns the quiz menu)."""
        if interaction.guild is None:
            from views.quiz.menu import QuizHomeView

            policy = QuizPolicy()
            return home_embed(policy), QuizHomeView(interaction.user, 0, self, policy)
        return await open_home(interaction.user, interaction.guild.id, self)

    # ---------------------------------------------------------------- members

    @commands.guild_only()
    @commands.command(name="quiz")
    async def quiz(self, ctx: commands.Context, *, topic: str = "") -> None:
        """Open the quiz menu, or start at once: ``!quiz bloons``."""
        if not topic.strip():
            embed, view = await open_home(ctx.author, ctx.guild.id, self)
            await send_panel(ctx, embed=embed, view=view)
            return
        key = topics.find(topic) or await self._own_topic(
            ctx.guild.id,
            ctx.channel,
            topic,
        )
        if key is None:
            known = ", ".join(f"`!quiz {t.words[0]}`" for t in topics.TOPICS.values())
            await ctx.send(
                f"I have no quiz about that yet. Try {known} or `!quiz mixed`.",
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return
        try:
            quiz = await build_solo(
                self,
                ctx.author,
                ctx.guild.id,
                topic=key,
                mode="classic",
                length=DEFAULT_LENGTH,
                channel=ctx.channel,
            )
        except QuizError as exc:
            await ctx.send(f"❌ {exc}")
            return
        embed = quiz.first_screen()
        top, file = picture_parts(embed, quiz.picture)
        await send_panel(ctx, embed=embed, view=quiz, file=file, top=top)

    @app_commands.command(
        name="quiz",
        description="Play a quiz: alone, against someone, or with everybody.",
    )
    @app_commands.guild_only()
    @app_commands.describe(
        topic="Start at once with this topic (default: open the menu).",
        opponent="Challenge this member.",
        mode="How to play (default: Classic).",
        level="How hard it is (default: what you chose last).",
    )
    @app_commands.choices(
        mode=[
            app_commands.Choice(name=f"{m.label}: {m.description}", value=m.key)
            for m in MODES.values()
        ],
        level=[
            app_commands.Choice(name=f"{level.emoji} {level.label}", value=level.key)
            for level in LEVELS.values()
        ],
    )
    async def quiz_slash(
        self,
        interaction: discord.Interaction,
        topic: str = "",
        opponent: discord.Member | None = None,
        mode: str = "classic",
        level: int | None = None,
    ) -> None:
        if interaction.guild is None or not await safe_defer(
            interaction,
            ephemeral=True,
        ):
            return
        if not topic and opponent is None and mode == "classic" and level is None:
            embed, view = await open_home(interaction.user, interaction.guild.id, self)
            view.message = await safe_followup(
                interaction,
                embed=embed,
                view=view,
                ephemeral=True,
            )
            return
        key = topics.find(topic) if topic else topics.MIXED
        key = key or await self._own_topic(
            interaction.guild.id,
            interaction.channel,
            topic,
        )
        rules = MODES.get(mode)
        try:
            if key is None:
                raise QuizError(
                    "I have no quiz about that yet. Pick one from the list."
                )
            if rules is None:
                raise QuizError("That game mode does not exist.")
            if opponent is not None:
                if not rules.group:
                    raise QuizError(f"{rules.label} is for playing alone.")
                url = await start_group(
                    self,
                    interaction.guild,
                    interaction.channel,
                    interaction.user,
                    topic=key,
                    mode=mode,
                    length=DEFAULT_LENGTH,
                    opponent=opponent,
                    level=LEVELS.get(level or 0),
                )
                await safe_followup(
                    interaction,
                    f"Your challenge is posted: {url}",
                    ephemeral=True,
                )
                return
            if not rules.solo:
                raise QuizError(
                    f"{rules.label} needs more players. Pick an opponent, or press "
                    "**With everybody** in `/quiz`.",
                )
            quiz = await build_solo(
                self,
                interaction.user,
                interaction.guild.id,
                topic=key,
                mode=mode,
                length=DEFAULT_LENGTH,
                level=LEVELS.get(level or 0),
                channel=interaction.channel,
            )
        except QuizError as exc:
            await safe_followup(interaction, f"❌ {exc}", ephemeral=True)
            return
        embed = quiz.first_screen()
        top, file = picture_parts(embed, quiz.picture)
        quiz.message = await safe_followup(
            interaction,
            embed=embed,
            top=top,
            file=file,
            view=quiz,
            ephemeral=True,
        )

    @quiz_slash.autocomplete("topic")
    async def _topic_choices(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        if interaction.guild_id is None:
            return []
        policy = await self.policy(interaction.guild_id)
        wanted = current.casefold()
        own = await community_choices(
            interaction.guild_id,
            policy,
            interaction.channel,
        )
        return [
            app_commands.Choice(name=topics.label(key), value=key)
            for key in (topics.MIXED, *policy.topics, *(q.key for q in own))
            if wanted in topics.label(key).casefold() or wanted in key
        ][:25]

    async def _own_topic(
        self,
        guild_id: int,
        channel: object,
        text: str,
    ) -> str | None:
        """A quiz of this server by its key (from the list) or its title."""
        if community.is_community(text):
            return text  # whether it may be played is checked when it is drawn
        wanted = " ".join(text.casefold().split())
        policy = await self.policy(guild_id)
        for quiz in await community_choices(guild_id, policy, channel):
            if quiz.title.casefold() == wanted:
                return quiz.key
        return None

    @commands.Cog.listener()
    async def on_raw_member_remove(
        self,
        payload: discord.RawMemberRemoveEvent,
    ) -> None:
        """A member's quizzes do not outlive their stay."""
        try:
            await community_quiz_service.forget_member(
                payload.guild_id,
                payload.user.id,
            )
        except Exception:  # noqa: BLE001
            logger.exception("quiz: quizzes of a member who left were kept")

    # ------------------------------------------------------------------ staff

    @commands.guild_only()
    @commands.command(name="quizadmin")
    @perms_or_owner(manage_channels=True)
    async def quizadmin(self, ctx: commands.Context) -> None:
        """Start, plan or stop a quiz for everybody, and choose the topics."""

        async def build(
            interaction: discord.Interaction,
        ) -> tuple[discord.Embed, discord.ui.View]:
            return await open_admin(interaction.user, interaction.guild_id, self)

        await launch_private(ctx, build, permission="manage_channels")

    @app_commands.command(
        name="quizadmin",
        description="Start, plan or stop a quiz for everybody, and choose the topics.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_channels=True)
    @app_perms_or_owner(manage_channels=True)
    async def quizadmin_slash(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not await safe_defer(
            interaction,
            ephemeral=True,
        ):
            return
        embed, view = await open_admin(interaction.user, interaction.guild.id, self)
        view.message = await safe_followup(
            interaction,
            embed=embed,
            view=view,
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(QuizCog(bot))

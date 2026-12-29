"""``!quizadmin`` / ``/quizadmin``: what runs, what is planned, what is on."""

from __future__ import annotations

from typing import Any

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import community_quiz_service, quiz_plan_service
from services.quiz import community, topics
from services.quiz.config import SUBSYSTEM, QuizPolicy
from services.quiz.levels import LEVELS
from services.quiz_plan_service import Plan
from services.settings_mutation import (
    SettingsMutationError,
    SettingsMutationPipeline,
    UnauthorizedSettingsMutationError,
)
from utils.duration import format_duration
from views.base import HubView
from views.quiz.community import staff_list
from views.quiz.group import GroupQuiz, is_quiz_staff
from views.quiz.menu import GROUP, PLAN, QuizSetupView, community_choices
from views.quiz.plan import plan_line
from views.quiz.render import QUIZ_COLOR, QUIZ_EMOJI, mode_text
from views.score_style import StyleButton, style_label


def running_in(cog: Any, guild_id: int) -> list[GroupQuiz]:
    return [quiz for quiz in cog.quizzes.values() if quiz.guild.id == guild_id]


def admin_embed(
    policy: QuizPolicy,
    running: list[GroupQuiz],
    plans: list[Plan],
) -> discord.Embed:
    embed = discord.Embed(
        title=f"{QUIZ_EMOJI} Quiz admin",
        description="Start or plan a quiz for everybody, or choose what can be played.",
        color=QUIZ_COLOR,
    )
    embed.add_field(
        name="Running now",
        value="\n".join(
            f"• {quiz.channel.mention} · {topics.markdown_label(quiz.topic)} · "  # type: ignore[union-attr]
            f"{mode_text(quiz.mode, quiz.length)} · {quiz.level.label} · {len(quiz.player_ids)} players"
            for quiz in running
        )
        or "Nothing",
        inline=False,
    )
    shown: list[str] = []
    left_out = 0
    for line in map(plan_line, plans):
        if sum(len(text) + 1 for text in shown) + len(line) > 980:
            left_out += 1
        else:
            shown.append(line)
    if left_out:
        shown.append(f"…and {left_out} more")
    embed.add_field(name="Planned", value="\n".join(shown) or "Nothing", inline=False)
    embed.add_field(
        name="Topics",
        value="\n".join(
            f"{'✅' if key in policy.topics else '⬜'} {topics.label(key)} · "
            + (f"{count} questions" if count else "⚠️ no questions could be loaded")
            for key in topics.TOPICS
            for count in (len(topics.questions_for(key)),)
        ),
        inline=False,
    )
    embed.add_field(
        name="Rules",
        value=(
            "⏳ Seconds per question: "
            + ", ".join(
                f"{level.label} {level.seconds(policy.question_seconds)}"
                for level in LEVELS.values()
            )
            + "\n"
            "👥 A quiz for everybody can be started by "
            + ("every member" if policy.members_can_host else "staff only")
            + f"\n🎨 Style: {style_label(policy.style)}"
        ),
        inline=False,
    )
    return embed


async def open_admin(
    user: discord.Member | discord.User,
    guild_id: int,
    cog: Any,
) -> tuple[discord.Embed, QuizAdminView]:
    policy = await cog.policy(guild_id)
    running = running_in(cog, guild_id)
    plans = await quiz_plan_service.for_guild(guild_id)
    if any(community.is_community(p.topic) for p in plans):
        await community_quiz_service.of_server(guild_id)  # their titles
    return admin_embed(policy, running, plans), QuizAdminView(
        user,
        guild_id,
        cog,
        policy,
        running,
        plans,
    )


class QuizAdminView(HubView):
    """The staff page. Every action checks the rights again."""

    SUBSYSTEM = "quiz"

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int,
        cog: Any,
        policy: QuizPolicy,
        running: list[GroupQuiz],
        plans: list[Plan],
    ) -> None:
        super().__init__(author)
        self.guild_id = guild_id
        self.cog = cog
        self.policy = policy
        self.add_item(_TopicsSelect(self))
        if running:
            self.add_item(_StopSelect(self, running))
        if plans:
            self.add_item(_RemovePlanSelect(self, plans))
        self.add_item(StyleButton(row=2))
        self.host.label = (
            "Let only staff start quizzes"
            if policy.members_can_host
            else "Let every member start quizzes"
        )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not await super().interaction_check(interaction):
            return False
        if is_quiz_staff(interaction.user):
            return True
        await safe_followup(
            interaction,
            "❌ You need the **Manage Channels** permission for this.",
            ephemeral=True,
        )
        return False

    async def reload(self, interaction: discord.Interaction) -> None:
        embed, view = await open_admin(interaction.user, self.guild_id, self.cog)
        view.message = interaction.message
        await safe_edit(interaction, embed=embed, view=view)

    async def save(
        self,
        interaction: discord.Interaction,
        name: str,
        value: object,
    ) -> None:
        """Store one setting and show the page anew."""
        if not await safe_defer(interaction):
            return
        try:
            await SettingsMutationPipeline().set_value(
                interaction.guild,
                SUBSYSTEM,
                name,
                value,
                interaction.user,
            )
        except UnauthorizedSettingsMutationError:
            await safe_followup(
                interaction,
                "Only server admins can change this.",
                ephemeral=True,
            )
            return
        except SettingsMutationError:
            await safe_followup(
                interaction,
                "That could not be saved. At least one topic must stay on.",
                ephemeral=True,
            )
            return
        await self.reload(interaction)

    @discord.ui.button(
        label="Community quizzes",
        emoji="✏️",
        style=discord.ButtonStyle.secondary,
        row=4,
    )
    async def community_button(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if not await safe_defer(interaction):
            return
        embed, view = await staff_list(interaction.user, self.guild_id, self.cog)
        view.message = interaction.message
        await safe_edit(interaction, embed=embed, view=view)

    @discord.ui.button(
        label="Start a quiz here",
        emoji="▶️",
        style=discord.ButtonStyle.success,
        row=2,
    )
    async def start(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await self._choose(interaction, GROUP)

    @discord.ui.button(
        label="Plan a quiz",
        emoji="🗓️",
        style=discord.ButtonStyle.primary,
        row=2,
    )
    async def plan(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await self._choose(interaction, PLAN)

    async def _choose(self, interaction: discord.Interaction, purpose: str) -> None:
        view = QuizSetupView(
            interaction.user,
            self.guild_id,
            self.cog,
            self.policy,
            purpose=purpose,
            quizzes=await community_choices(
                self.guild_id,
                self.policy,
                interaction.channel,
            ),
        )
        view.message = interaction.message
        await safe_edit(interaction, embed=view.build_embed(), view=view)

    @discord.ui.button(
        label="Who may start",
        emoji="👥",
        style=discord.ButtonStyle.secondary,
        row=2,
    )
    async def host(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await self.save(
            interaction,
            "members_can_host",
            not self.policy.members_can_host,
        )

    @discord.ui.button(
        label="Refresh",
        emoji="🔄",
        style=discord.ButtonStyle.secondary,
        row=2,
    )
    async def refresh(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if await safe_defer(interaction):
            await self.reload(interaction)


class _TopicsSelect(discord.ui.Select):
    def __init__(self, page: QuizAdminView) -> None:
        super().__init__(
            placeholder="Topics that can be played",
            min_values=1,
            max_values=len(topics.TOPICS),
            options=[
                discord.SelectOption(
                    label=topic.label,
                    value=topic.key,
                    emoji=topic.emoji,
                    default=topic.key in page.policy.topics,
                )
                for topic in topics.TOPICS.values()
            ],
            row=0,
        )
        self.page = page

    async def callback(self, interaction: discord.Interaction) -> None:
        off = [key for key in topics.TOPICS if key not in self.values]
        await self.page.save(interaction, "topics_off", ",".join(off))


class _StopSelect(discord.ui.Select):
    def __init__(self, page: QuizAdminView, running: list[GroupQuiz]) -> None:
        super().__init__(
            placeholder="Stop a quiz",
            options=[
                discord.SelectOption(
                    label=f"#{getattr(quiz.channel, 'name', 'channel')}"[:100],
                    value=str(quiz.channel.id),
                    description=topics.label(quiz.topic)[:100],
                )
                for quiz in running
            ],
            row=1,
        )
        self.page = page

    async def callback(self, interaction: discord.Interaction) -> None:
        quiz = self.page.cog.quizzes.get(int(self.values[0]))
        if quiz is None or quiz.guild.id != self.page.guild_id:
            await safe_followup(
                interaction, "That quiz is already done.", ephemeral=True
            )
            return
        quiz.call_off(f"{interaction.user.mention} stopped the quiz.")
        await safe_followup(interaction, "The quiz stops.", ephemeral=True)


class _RemovePlanSelect(discord.ui.Select):
    """Fits one menu: a server has at most ``MAX_PLANS`` plans."""

    def __init__(self, page: QuizAdminView, plans: list[Plan]) -> None:
        guild = page.cog.bot.get_guild(page.guild_id)
        options = []
        for number, plan in enumerate(plans, start=1):
            channel = guild.get_channel_or_thread(plan.channel_id) if guild else None
            rhythm = (
                f"every {format_duration(plan.every_seconds)}"
                if plan.every_seconds
                else "once"
            )
            options.append(
                discord.SelectOption(
                    label=f"{number}. {topics.label(plan.topic)}, {rhythm}"[:100],
                    value=str(plan.id),
                    description=f"#{getattr(channel, 'name', 'deleted channel')}"[:100],
                ),
            )
        super().__init__(placeholder="Remove a planned quiz", options=options, row=3)
        self.page = page

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction):
            return
        await quiz_plan_service.remove(self.page.guild_id, int(self.values[0]))
        await self.page.reload(interaction)

"""``!quizadmin`` / ``/quizadmin``: what runs, what is on, and starting one."""

from __future__ import annotations

from typing import Any

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services.quiz import topics
from services.quiz.config import SUBSYSTEM, QuizPolicy
from services.settings_mutation import (
    SettingsMutationError,
    SettingsMutationPipeline,
    UnauthorizedSettingsMutationError,
)
from views.base import HubView
from views.quiz.group import GroupQuiz, is_quiz_staff
from views.quiz.menu import GROUP, QuizSetupView
from views.quiz.render import QUIZ_COLOR, QUIZ_EMOJI, mode_text


def running_in(cog: Any, guild_id: int) -> list[GroupQuiz]:
    return [quiz for quiz in cog.quizzes.values() if quiz.guild.id == guild_id]


def admin_embed(policy: QuizPolicy, running: list[GroupQuiz]) -> discord.Embed:
    embed = discord.Embed(
        title=f"{QUIZ_EMOJI} Quiz admin",
        description="Start a quiz for everybody, stop one, or choose what can be played.",
        color=QUIZ_COLOR,
    )
    embed.add_field(
        name="Running now",
        value="\n".join(
            f"• {quiz.channel.mention} · {topics.label(quiz.topic)} · "  # type: ignore[union-attr]
            f"{mode_text(quiz.mode, quiz.length)} · {len(quiz.player_ids)} players"
            for quiz in running
        )
        or "Nothing",
        inline=False,
    )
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
            f"⏳ {policy.question_seconds} seconds per question\n"
            "👥 A quiz for everybody can be started by "
            + ("every member" if policy.members_can_host else "staff only")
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
    return admin_embed(policy, running), QuizAdminView(
        user,
        guild_id,
        cog,
        policy,
        running,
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
    ) -> None:
        super().__init__(author)
        self.guild_id = guild_id
        self.cog = cog
        self.policy = policy
        self.add_item(_TopicsSelect(self))
        if running:
            self.add_item(_StopSelect(self, running))
        self.host.label = (
            "Only staff may start quizzes"
            if policy.members_can_host
            else "Every member may start quizzes"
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
        view = QuizSetupView(
            interaction.user,
            self.guild_id,
            self.cog,
            self.policy,
            purpose=GROUP,
        )
        view.message = interaction.message
        await safe_edit(interaction, embed=view.build_embed(), view=view)

    @discord.ui.button(
        label="Who may start",
        emoji="👥",
        style=discord.ButtonStyle.secondary,
        row=3,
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

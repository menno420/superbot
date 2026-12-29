"""Planning a quiz: the form with the times, and how a plan reads."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord

from core.runtime.interaction_helpers import safe_defer, safe_followup
from services import quiz_plan_service
from services.quiz import topics
from services.quiz.levels import level_of
from services.quiz.match import MODES
from services.quiz_plan_service import Plan
from services.quiz_service import QuizError
from utils.duration import format_duration
from views.quiz.render import mode_text

if TYPE_CHECKING:
    from views.quiz.menu import QuizSetupView


def plan_line(plan: Plan) -> str:
    """One plan on the staff page."""
    moment = f"<t:{int(plan.next_at.timestamp())}:f>"
    line = (
        f"• {moment} · <#{plan.channel_id}> · {topics.markdown_label(plan.topic)} · "
        f"{mode_text(MODES[plan.mode], plan.length)} · "
        f"{level_of(plan.difficulty).label}"
    )
    if plan.every_seconds:
        line += f" · 🔁 every {format_duration(plan.every_seconds)}"
    if plan.problem:
        line += f"\n-# ⚠️ Last time it did not start: {plan.problem}"
    return line


class PlanModal(discord.ui.Modal, title="When should it start?"):  # type: ignore[call-arg]
    """Three times: the first start, the rhythm, and how long people can join."""

    delay: discord.ui.TextInput = discord.ui.TextInput(
        label="Starts after",
        placeholder="30m, 2h, 1d or 1h30m",
        max_length=20,
    )
    every: discord.ui.TextInput = discord.ui.TextInput(
        label="Repeat every (empty: only once)",
        placeholder="6h, 1d or 1w",
        required=False,
        max_length=20,
    )
    join: discord.ui.TextInput = discord.ui.TextInput(
        label="Time to join",
        default="2m",
        required=False,
        max_length=20,
    )

    def __init__(self, setup: QuizSetupView) -> None:
        super().__init__()
        self.setup = setup

    async def on_submit(self, interaction: discord.Interaction) -> None:
        from views.quiz.admin import open_admin
        from views.quiz.group import is_quiz_staff

        setup = self.setup
        if not await safe_defer(interaction):
            return
        try:
            if not is_quiz_staff(interaction.user) or interaction.channel_id is None:
                raise QuizError("Only staff can plan a quiz.")
            when = quiz_plan_service.read_when(
                self.delay.value,
                self.every.value,
                self.join.value,
            )
            await quiz_plan_service.add(
                guild_id=setup.guild_id,
                channel_id=interaction.channel_id,
                created_by=interaction.user.id,
                topic=setup.topic,
                mode=setup.mode.key,
                length=setup.length,
                difficulty=setup.level.key,
                when=when,
            )
        except QuizError as exc:
            await safe_followup(interaction, f"❌ {exc}", ephemeral=True)
            return
        embed, view = await open_admin(interaction.user, setup.guild_id, setup.cog)
        view.message = setup.message
        await interaction.edit_original_response(embed=embed, view=view)
        setup.stop()

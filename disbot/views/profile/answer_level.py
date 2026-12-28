"""Private AI choices, constrained again when a member saves and on each request."""

from __future__ import annotations

import discord

from core.runtime.ai.contracts import AIScope
from core.runtime.interaction_helpers import safe_defer
from services.ai_context_service import member_scope
from services.ai_intelligence import PREFERENCE, Mode, member_options
from views.navigation import ParentBuilder, attach_back_button
from views.profile.preference_scope import MyPreference
from views.scope_panel import Choice, InEffect, ScopeError, open_scope


async def show_answer_level(
    interaction: discord.Interaction, parent: ParentBuilder, label: str
) -> None:
    if not await safe_defer(interaction):
        return
    embed, panel = await open_scope(interaction, AnswerLevel())
    attach_back_button(
        panel,
        label=label,
        custom_id="profile:level_back",
        parent_builder=parent,
    )
    await interaction.edit_original_response(embed=embed, view=panel, attachments=[])


async def _options_for(interaction: discord.Interaction) -> tuple[Mode, str]:
    return await member_options(
        interaction.guild_id or 0,
        interaction.user.id,
        member=member_scope(interaction.user, getattr(interaction, "guild", None))
        == AIScope.USER,
    )


class AnswerLevel(MyPreference):
    choices: tuple[Choice, ...]

    def __init__(self) -> None:
        super().__init__("ai", PREFERENCE)
        self._options = self.choices

    async def read(self, interaction: discord.Interaction) -> InEffect:
        mode, blocked = await _options_for(interaction)
        self.choices = tuple(
            option
            for option in self._options
            if option.value == "auto" or (not blocked and option.value in mode.allowed)
        )
        saved = self._labels.get(mode.saved or "")
        standard = "Server settings" if blocked else self._labels["auto"]
        notes = (
            [blocked] if blocked else [f"Server maximum is **{mode.ceiling.title()}**."]
        )
        if saved and (blocked or mode.reason == "restricted"):
            notes.append(
                f"Your saved choice ({saved}) is paused. Choose Auto to clear it."
            )
        if not blocked:
            notes.append(
                "For one text answer, mention me first, e.g. "
                f"`@SuperBot [ai:{mode.allowed[-1]}] Your question`. "
                "The tag is visible in chat and won't change your saved choice."
            )
        notes.append("This changes neither access nor allowances.")
        return InEffect(
            value=standard if blocked else self._labels[mode.level],
            decided_by="you"
            if not blocked and mode.reason == "member"
            else "this server",
            levels=(
                ("Your saved choice", saved),
                (
                    "Server restriction",
                    blocked
                    or (mode.ceiling.title() if mode.reason == "restricted" else None),
                ),
            ),
            own=mode.saved,
            picked=None if blocked else mode.level,
            without=standard,
            notes=tuple(notes),
        )

    async def write(self, interaction: discord.Interaction, own: object | None) -> None:
        if not interaction.guild_id:
            raise ScopeError("Open My SuperBot in a server.")
        mode, blocked = await _options_for(interaction)
        if mode.reason == "unavailable":
            raise ScopeError(blocked)
        if own in (None, "auto"):
            await super().write(interaction, None)
            return
        if blocked or own not in mode.allowed:
            raise ScopeError(
                blocked or "That choice is unavailable here. Reopen AI answer level."
            )
        await super().write(interaction, own)

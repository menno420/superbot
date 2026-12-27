"""Private AI choices, constrained again when a member saves and on each request."""

from __future__ import annotations

import discord

from services.ai_intelligence import PREFERENCE, member_options
from views.profile.preference_scope import MyPreference
from views.scope_panel import Choice, InEffect, ScopeError


class AnswerLevel(MyPreference):
    choices: tuple[Choice, ...]

    def __init__(self) -> None:
        super().__init__("ai", PREFERENCE)
        self._options = self.choices

    async def read(self, interaction: discord.Interaction) -> InEffect:
        mode, blocked = await member_options(
            interaction.guild_id or 0, interaction.user.id
        )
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
        mode, blocked = await member_options(interaction.guild_id, interaction.user.id)
        if mode.reason == "unavailable":
            raise ScopeError(blocked)
        if own in (None, "auto"):
            await super().write(interaction, None)
            return
        if blocked or own not in mode.allowed:
            raise ScopeError(
                blocked or f"Choose up to {mode.ceiling.title()} in this server."
            )
        await super().write(interaction, own)

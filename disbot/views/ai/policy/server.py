"""AI for the whole server: off, only in chosen channels, or everywhere.

Two stored switches decide this (``ai_enabled`` and
``ai_natural_language_enabled``), and the second one makes the bot answer every
message. This page shows the pair as the one choice an owner has in mind. What
applies is read from the live resolver, like :mod:`views.ai.policy.where`.
"""

from __future__ import annotations

import discord

from core.runtime.ai.contracts import PolicyDenialReason
from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services.settings_mutation import (
    SettingsMutationError,
    SettingsMutationPipeline,
    UnauthorizedSettingsMutationError,
)
from views.ai.policy.where import server_decision
from views.base import interaction_is_admin
from views.scope_panel import Choice, InEffect, ScopedSetting, ScopeError

OFF, CHOSEN, EVERYWHERE = "off", "chosen", "everywhere"
_AI_OFF = (
    PolicyDenialReason.AI_GLOBALLY_DISABLED,
    PolicyDenialReason.GUILD_NOT_CONFIGURED,
)
_LABELS = {
    OFF: "Off",
    CHOSEN: "Only in channels I choose",
    EVERYWHERE: "Everywhere, to every message",
}


class ServerAI(ScopedSetting):
    """The server's AI switch, as one choice."""

    title = "🤖 AI replies in this server"
    follow_label = "Turn it off"
    audience = "This changes it for the whole server."
    choices = (
        Choice(OFF, _LABELS[OFF], "The bot never answers questions"),
        Choice(CHOSEN, _LABELS[CHOSEN], "Then press “This channel” to choose"),
        Choice(EVERYWHERE, _LABELS[EVERYWHERE], "Uses the most AI credit"),
    )

    def check(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not interaction_is_admin(interaction):
            raise ScopeError("Only server admins can change this.")

    async def read(self, interaction: discord.Interaction) -> InEffect:
        guild_id: int = interaction.guild_id  # type: ignore[assignment]
        decision = await server_decision(guild_id)
        # Read what the bot will do, not what was asked for: the two differ when
        # a save reached the settings but not the AI rules.
        if decision.reason_code in _AI_OFF:
            now = OFF
        elif decision.effective_mode == "disabled":
            now = CHOSEN
        else:
            now = EVERYWHERE
        notes = []
        if now == CHOSEN:
            notes.append("Press **This channel** in each channel where it may answer.")
        if now != OFF:
            notes.append(
                f"Members need level {decision.effective_min_level} and wait "
                f"{decision.effective_cooldown} seconds between answers. "
                "Admins need no level.",
            )
        return InEffect(
            value=_LABELS[now],
            decided_by="the server",
            levels=(("The standard", _LABELS[OFF]), ("The server", _LABELS[now])),
            own=None if now == OFF else now,
            picked=now,
            without=_LABELS[OFF],
            notes=tuple(notes),
        )

    async def write(self, interaction: discord.Interaction, own: object | None) -> None:
        switches: tuple[tuple[str, bool], ...] = (("ai_enabled", False),)
        if own in (CHOSEN, EVERYWHERE):
            # The master switch last, so the bot never answers more than asked.
            switches = (
                ("ai_natural_language_enabled", own == EVERYWHERE),
                ("ai_enabled", True),
            )
        pipeline = SettingsMutationPipeline()
        try:
            for name, value in switches:
                result = await pipeline.set_value(
                    interaction.guild,
                    "ai",
                    name,
                    value,
                    interaction.user,
                )
                if not result.projection_committed:
                    raise ScopeError(
                        "The bot has not taken this over yet, so nothing changed "
                        "in how it answers. Please choose it again.",
                    )
        except UnauthorizedSettingsMutationError as exc:
            raise ScopeError("Only server admins can change this.") from exc
        except SettingsMutationError as exc:
            raise ScopeError("That could not be saved. Please try again.") from exc

    def extras(self) -> list[discord.ui.Item]:
        return [OpenButton("This channel", "#️⃣", "hub:ai_here")]


class OpenButton(discord.ui.Button):  # type: ignore[type-arg]
    """Go to another settings page, in place."""

    def __init__(self, label: str, emoji: str, destination: str) -> None:
        super().__init__(label=label, emoji=emoji, row=2)
        self.destination = destination

    async def callback(self, interaction: discord.Interaction) -> None:
        from views.settings.destinations import DestinationError, open_destination

        if not await safe_defer(interaction):
            return
        try:
            embed, view = await open_destination(interaction, self.destination)
        except DestinationError as exc:
            await safe_followup(interaction, str(exc), ephemeral=True)
            return
        await safe_edit(interaction, embed=embed, view=view)


__all__ = ["CHOSEN", "EVERYWHERE", "OFF", "OpenButton", "ServerAI"]

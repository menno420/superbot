"""The button under a tournament match: each player chooses on a private screen.

Choices used to be typed in the match channel, where the opponent could read the first
one before answering.
"""

from __future__ import annotations

from typing import Protocol

import discord

from core.runtime.interaction_helpers import safe_followup
from views.rps.move_picker import _RpsMovePickerView


class TwoPlayers(Protocol):
    """What the button asks of a match."""

    mode: str

    def refusal(self, user_id: int) -> str | None: ...

    async def record_choice(self, user_id: int, move: str) -> str | None: ...


class RpsMatchView(discord.ui.View):
    """It lives as long as the match, which ends by itself when nobody moves."""

    def __init__(self, match: TwoPlayers, seconds: float) -> None:
        super().__init__(timeout=None)
        self.match = match
        self.seconds = seconds

    @discord.ui.button(
        label="Make your choice",
        emoji="✊",
        style=discord.ButtonStyle.blurple,
    )
    async def choose(self, interaction: discord.Interaction, _: discord.ui.Button):
        refused = self.match.refusal(interaction.user.id)
        if refused:
            await safe_followup(interaction, refused, ephemeral=True)
            return
        await safe_followup(
            interaction,
            "Only you can see this:",
            view=_RpsMovePickerView(
                interaction.user.id,
                self.match,
                self.match.mode,
                timeout=self.seconds,
            ),
            ephemeral=True,
        )

"""The buttons to choose from, for every variation, and the private screen for them.

In a match between two members nobody may see the other's choice, so each of them
gets their own private screen and the choice goes to the match (``record_choice``).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Protocol

import discord

from utils.rps_rules import DEFAULT_VARIATION, EMOJI, label, variation

PER_ROW = 5

Chosen = Callable[[discord.Interaction, str], Awaitable[None]]


class MoveButton(discord.ui.Button):
    """One choice; what a press does is up to the screen it is on."""

    def __init__(self, move: str, row: int, chosen: Chosen) -> None:
        super().__init__(
            label=move.capitalize(),
            emoji=EMOJI[move],
            style=discord.ButtonStyle.grey,
            row=row,
        )
        self.move = move
        self._chosen = chosen

    async def callback(self, interaction: discord.Interaction) -> None:
        await self._chosen(interaction, self.move)


def add_move_buttons(view: discord.ui.View, mode: str, chosen: Chosen) -> None:
    """Put a button for every choice of ``mode`` on ``view``, five in a row."""
    for number, move in enumerate(variation(mode).moves):
        view.add_item(MoveButton(move, number // PER_ROW, chosen))


class MatchOfTwo(Protocol):
    async def record_choice(self, user_id: int, move: str) -> str | None: ...


class _RpsMovePickerView(discord.ui.View):
    """The private screen of one player. ``record_choice`` may answer why not."""

    def __init__(
        self,
        user_id: int,
        parent: MatchOfTwo,
        mode: str = DEFAULT_VARIATION,
        *,
        timeout: float = 55,
    ) -> None:
        super().__init__(timeout=timeout)
        self.user_id = user_id
        self.parent = parent
        add_move_buttons(self, mode, self._pick)

    async def _pick(self, interaction: discord.Interaction, move: str) -> None:
        self.stop()
        await interaction.response.edit_message(
            content=f"You chose **{label(move)}**.",
            view=None,
        )
        refused = await self.parent.record_choice(self.user_id, move)
        if refused:
            await interaction.edit_original_response(content=refused)

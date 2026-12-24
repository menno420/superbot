"""A list to pick from that also works past Discord's 25 options."""

from __future__ import annotations

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit

_LIMIT = 25
_MORE = "__more__"


class MoreSelect(discord.ui.Select):
    """Up to 25 entries as they are; a longer list ends with "More…".

    "More…" turns the page and comes back to the first one after the last.
    Subclasses implement :meth:`picked`.
    """

    def __init__(
        self,
        entries: list[discord.SelectOption],
        *,
        placeholder: str,
        row: int,
    ) -> None:
        self._entries = entries
        self._start = 0
        super().__init__(placeholder=placeholder, options=self._page(), row=row)

    def _page(self) -> list[discord.SelectOption]:
        if len(self._entries) <= _LIMIT:
            return list(self._entries)
        page = self._entries[self._start : self._start + _LIMIT - 1]
        return [*page, discord.SelectOption(label="More…", value=_MORE, emoji="➡️")]

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction):
            return
        if self.values[0] != _MORE:
            await self.picked(interaction, self.values[0])
            return
        self._start += _LIMIT - 1
        if self._start >= len(self._entries):
            self._start = 0
        self.options = self._page()
        await safe_edit(interaction, view=self.view)

    async def picked(self, interaction: discord.Interaction, value: str) -> None:
        """Act on the chosen entry; the interaction is already answered."""
        raise NotImplementedError


__all__ = ["MoreSelect"]

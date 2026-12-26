"""The signs for a state, the same on every screen.

A service decides which state something is in; a screen only draws it. Each sign
has its own shape and always comes with a word, so nothing depends on colour.
"""

from __future__ import annotations

from enum import Enum

import discord


class State(Enum):
    """``sign``, default ``word`` and embed ``color``."""

    WORKING = ("✅", "Working", 0x2B9A78)
    PREPARED = ("📝", "Prepared", 0x5865F2)
    BUSY = ("⏳", "Busy", 0x5865F2)
    PARTLY = ("⚠️", "Partly works", 0xB8921A)
    NEEDS_YOU = ("🔧", "Needs you", 0xB8921A)
    BLOCKED = ("⛔", "Can't", 0xCF3F66)
    OFF = ("➖", "Off", 0x80848E)
    UNKNOWN = ("❔", "Can't tell", 0x80848E)

    @property
    def sign(self) -> str:
        return self.value[0]

    @property
    def word(self) -> str:
        return self.value[1]

    @property
    def color(self) -> discord.Color:
        return discord.Color(self.value[2])

    def says(self, text: str | None = None) -> str:
        """``✅ Working``, or the sign with other words."""
        return f"{self.sign} {text or self.word}"


__all__ = ["State"]

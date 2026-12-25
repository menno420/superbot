"""Ready-made channel types: what works in a mine, an arena, a chat channel.

A type is a set of on/off choices for one channel or category, applied through
:func:`services.command_routing.set_place`. It decides about what people play and
look up. It leaves levels, thank-you points, tickets, giveaways and sign-ups alone:
those have buttons in channels, and a button must not die because of a type.
"""

from __future__ import annotations

from dataclasses import dataclass

from services.command_routing import place_features
from utils.subsystem_registry import SUBSYSTEMS

_COINS = frozenset({"economy", "inventory", "treasury"})
_RANKS = frozenset({"leaderboard", "community_spotlight"})
_REST = frozenset(
    {"games", "btd6", "project_moon", "utility", "general", "four_twenty"},
)


@dataclass(frozen=True)
class ChannelType:
    """One ready-made type; ``on`` is ``None`` when everything is."""

    slug: str
    emoji: str
    name: str
    about: str
    on: frozenset[str] | None

    def choices(self) -> dict[str, bool]:
        """On or off for everything a type decides about."""
        return {key: self.on is None or key in self.on for key in decided_by_types()}


def decided_by_types() -> list[str]:
    """Every feature a type switches; a new game joins by itself."""
    return [
        key
        for key in place_features()
        if key in _COINS | _RANKS | _REST
        or SUBSYSTEMS[key].get("parent_hub") == "games"
    ]


TYPES = (
    ChannelType(
        "mine",
        "⛏️",
        "Mine",
        "Mining, crafting and characters.",
        frozenset({"mining"}) | _COINS | _RANKS,
    ),
    ChannelType(
        "wilds",
        "🌲",
        "Wilds",
        "Fishing, creatures and the farm.",
        frozenset({"fishing", "creature", "farm"}) | _COINS | _RANKS,
    ),
    ChannelType(
        "arena",
        "⚔️",
        "Arena",
        "Duels, Rock Paper Scissors and card games.",
        frozenset({"deathmatch", "rps_tournament", "casino", "blackjack"})
        | _COINS
        | _RANKS,
    ),
    ChannelType(
        "adventures",
        "🏰",
        "Adventures",
        "Stories to play together.",
        frozenset({"adventure"}) | _COINS | _RANKS,
    ),
    ChannelType(
        "bloons",
        "🎈",
        "Bloons",
        "Everything about Bloons.",
        frozenset({"btd6"}) | _RANKS,
    ),
    ChannelType(
        "chat",
        "💬",
        "Chat only",
        "Talking, without games.",
        frozenset(),
    ),
    ChannelType(
        "everything",
        "🎪",
        "Everything",
        "All of it, also what is off for the whole server.",
        None,
    ),
)

__all__ = ["TYPES", "ChannelType", "decided_by_types"]

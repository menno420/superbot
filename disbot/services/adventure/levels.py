"""How hard an adventure is: one row per level."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Level:
    key: int  # stored with the adventure
    label: str
    emoji: str
    description: str
    target: int  # added to what a roll needs
    health: float  # times the health of an enemy
    damage: int  # added to what it hits for
    # Health for every hero after the first; a party also protects itself.
    per_hero: float = 1.15


EASY = Level(
    1, "Easy", "🟢", "easier rolls, weaker enemies", target=-2, health=0.8, damage=-1
)
NORMAL = Level(
    2,
    "Normal",
    "🟡",
    "think in a fight, and you will make it",
    target=0,
    health=1.1,
    damage=0,
)
HARD = Level(
    3,
    "Hard",
    "🔴",
    "harder rolls, strong enemies; bring friends",
    target=2,
    health=1.45,
    damage=2,
)
LEGEND = Level(
    4,
    "Legend",
    "💀",
    "for a team that has learned many skills; you will lose sometimes",
    target=4,
    health=2.4,
    damage=6,
    per_hero=2.4,
)
LEVELS: dict[int, Level] = {each.key: each for each in (EASY, NORMAL, HARD, LEGEND)}


def level_of(key: int | None) -> Level:
    """The level behind a stored number; Normal when there is none."""
    return LEVELS.get(key or 0, NORMAL)


__all__ = ["EASY", "HARD", "LEGEND", "LEVELS", "NORMAL", "Level", "level_of"]

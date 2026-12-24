"""Who you can be, and what each hero is good at.

A hero is one row. ``skills`` are added to a roll of the d20; ``special`` is
the move only this hero has in a fight.
"""

from __future__ import annotations

from dataclasses import dataclass

SKILLS: dict[str, tuple[str, str]] = {
    "might": ("💪", "Might"),
    "agility": ("🤸", "Agility"),
    "wits": ("🧠", "Wits"),
    "heart": ("💛", "Heart"),
}

GUARD = "guard"
TRIP = "trip"
FIREBALL = "fireball"
MEND = "mend"


@dataclass(frozen=True)
class Special:
    key: str
    label: str
    emoji: str
    description: str


SPECIALS: dict[str, Special] = {
    s.key: s
    for s in (
        Special(GUARD, "Shield wall", "🛡️", "nobody is hurt this round"),
        Special(TRIP, "Trip", "🪢", "a small hit, and the enemy loses its turn"),
        Special(FIREBALL, "Fireball", "🔥", "a very hard hit"),
        Special(MEND, "Mend", "✨", "everybody gets health back"),
    )
}


@dataclass(frozen=True)
class HeroClass:
    key: str
    label: str
    emoji: str
    health: int
    power: int  # added to the d6 of a hit
    skills: dict[str, int]
    special: str
    description: str


HEROES: dict[str, HeroClass] = {
    h.key: h
    for h in (
        HeroClass(
            "warrior",
            "Warrior",
            "⚔️",
            34,
            4,
            {"might": 4, "agility": 1, "wits": 0, "heart": 1},
            GUARD,
            "strong, and protects the others",
        ),
        HeroClass(
            "scout",
            "Scout",
            "🏹",
            28,
            4,
            {"might": 1, "agility": 4, "wits": 1, "heart": 0},
            TRIP,
            "quick, and good with ropes and rods",
        ),
        HeroClass(
            "mage",
            "Mage",
            "🔮",
            25,
            3,
            {"might": 0, "agility": 1, "wits": 4, "heart": 1},
            FIREBALL,
            "reads old signs, and hits hardest",
        ),
        HeroClass(
            "healer",
            "Healer",
            "🌿",
            28,
            3,
            {"might": 1, "agility": 0, "wits": 1, "heart": 4},
            MEND,
            "talks well, and keeps everybody going",
        ),
    )
}


__all__ = [
    "FIREBALL",
    "GUARD",
    "HEROES",
    "MEND",
    "SKILLS",
    "SPECIALS",
    "TRIP",
    "HeroClass",
    "Special",
]

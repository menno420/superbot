"""Who you can be, and what each hero is good at.

A hero is one row. ``skills`` are added to a roll of the d20; ``special`` is
the move only this hero has in a fight.
"""

from __future__ import annotations

from dataclasses import dataclass

from services.fights.moves import (
    FIREBALL,
    FORCE,
    GUARD,
    IMPROVISE,
    MAGIC,
    MEND,
    SPECIALS,
    TRIP,
    Special,
)

SKILLS: dict[str, tuple[str, str]] = {
    "might": ("💪", "Might"),
    "agility": ("🤸", "Agility"),
    "wits": ("🧠", "Wits"),
    "heart": ("💛", "Heart"),
}

# Which stat of a member's character (utils.characters) carries a skill, and which
# one a move in a fight trains.
SKILL_STATS: dict[str, str] = {
    "might": "strength",
    "agility": "agility",
    "wits": "wits",
    "heart": "heart",
}


@dataclass(frozen=True)
class HeroClass:
    key: str
    label: str
    emoji: str
    health: int
    power: int
    skills: dict[str, int]
    special: str
    description: str
    kind: str = FORCE  # what a normal hit is made of

    @property
    def hit(self) -> float:
        """A normal hit, on average."""
        return 3.5 + self.power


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
            MAGIC,
        ),
        HeroClass(
            "healer",
            "Healer",
            "🌿",
            30,
            4,
            {"might": 1, "agility": 0, "wits": 1, "heart": 4},
            MEND,
            "talks well, and keeps everybody going",
            MAGIC,
        ),
        HeroClass(
            "wanderer",
            "Wanderer",
            "🧭",
            33,
            4,
            {"might": 2, "agility": 2, "wits": 2, "heart": 2},
            IMPROVISE,
            "a bit of everything, never quite the best",
        ),
    )
}


__all__ = [
    "FIREBALL",
    "GUARD",
    "IMPROVISE",
    "HEROES",
    "MEND",
    "SKILLS",
    "SPECIALS",
    "SKILL_STATS",
    "TRIP",
    "HeroClass",
    "Special",
]

"""Who you can be, the six stats, and how both grow. Pure: no Discord, no database.

A stat grows by playing: every action that earns game XP trains the stats in
:data:`TRAINS`. A character starts ahead in two stats, learns those faster and one
slower. The Wanderer, who everybody is until they choose, starts at nothing and
gets extra XP in all the other stats with everything they do. Nothing is ever
closed to anybody: every character can master every stat.

XP is counted in hundredths (``POINTS`` per XP), because actions give only a few XP
and a quarter of three would otherwise round to nothing.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from utils.db.xp import level_progress
from utils.equipment import EffectiveStats

RGB = tuple[int, int, int]

POINTS = 100

STRENGTH = "strength"
AGILITY = "agility"
WITS = "wits"
MAGIC = "magic"
HEART = "heart"
LUCK = "luck"


@dataclass(frozen=True)
class Stat:
    key: str
    label: str
    emoji: str
    color: RGB
    trained_by: str
    helps: str


STATS: dict[str, Stat] = {
    s.key: s
    for s in (
        Stat(
            STRENGTH,
            "Strength",
            "💪",
            (222, 92, 76),
            "mining, duels",
            "+1 damage and mining power per 5 levels",
        ),
        Stat(
            AGILITY,
            "Agility",
            "🤸",
            (96, 196, 120),
            "fishing",
            "better rolls in adventures",
        ),
        Stat(
            WITS,
            "Wits",
            "🧠",
            (110, 170, 240),
            "quizzes, crafting",
            "better rolls in adventures",
        ),
        Stat(
            MAGIC,
            "Magic",
            "✨",
            (160, 134, 244),
            "creature battles, exploring",
            "stronger special moves in adventures",
        ),
        Stat(
            HEART,
            "Heart",
            "💛",
            (240, 190, 80),
            "the farm, catching creatures",
            "+2 health in duels per level",
        ),
        Stat(
            LUCK,
            "Luck",
            "🍀",
            (130, 214, 130),
            "exploring, depth records, fishing",
            "+1 luck per 5 levels",
        ),
    )
}

# Which stats an action trains, and in what share.
TRAINS: dict[str, dict[str, float]] = {
    "mine": {STRENGTH: 1},
    "harvest": {STRENGTH: 1},
    "explore": {MAGIC: 0.5, LUCK: 0.5},
    "depth_record": {LUCK: 1},
    "craft": {WITS: 1},
    "quick_craft": {WITS: 1},
    "repair": {WITS: 1},
    "fish": {AGILITY: 0.75, LUCK: 0.25},
    "collect_eggs": {HEART: 1},
    "catch": {HEART: 1},
    "battle_win": {MAGIC: 1},
    "quiz": {WITS: 1},
    "duel": {STRENGTH: 1},
    "duel_win": {STRENGTH: 1},
}


@dataclass(frozen=True)
class Character:
    key: str
    label: str
    emoji: str
    color: RGB
    about: str
    ahead: Mapping[str, int]  # stat -> level at the start
    learns: Mapping[str, float]  # stat -> how fast
    others: float = 0.0  # extra XP, spread over the stats an action does not train


WANDERER = "wanderer"

CHARACTERS: dict[str, Character] = {
    c.key: c
    for c in (
        Character(
            WANDERER,
            "Wanderer",
            "🧭",
            (150, 150, 160),
            "Starts with nothing and learns from everything: whatever you do, "
            "all your other stats grow a little too.",
            {},
            {},
            others=0.3,
        ),
        Character(
            "warrior",
            "Warrior",
            "⚔️",
            (214, 84, 70),
            "Hits hard and stands in front of the others.",
            {STRENGTH: 3, HEART: 2},
            {STRENGTH: 1.5, HEART: 1.25, MAGIC: 0.75},
        ),
        Character(
            "scout",
            "Scout",
            "🏹",
            (86, 180, 110),
            "Quick, lucky, and good at not being seen.",
            {AGILITY: 3, LUCK: 2},
            {AGILITY: 1.5, LUCK: 1.25, HEART: 0.75},
        ),
        Character(
            "mage",
            "Mage",
            "🔮",
            (150, 126, 240),
            "Reads old signs and throws fire.",
            {MAGIC: 3, WITS: 2},
            {MAGIC: 1.5, WITS: 1.25, STRENGTH: 0.75},
        ),
        Character(
            "healer",
            "Healer",
            "🌿",
            (236, 206, 110),
            "Keeps everybody going, and talks well.",
            {HEART: 3, MAGIC: 2},
            {HEART: 1.5, MAGIC: 1.25, AGILITY: 0.75},
        ),
    )
}


def character_of(key: str | None) -> Character:
    """The character, or the Wanderer for nobody and for one that is gone."""
    return CHARACTERS.get(key or WANDERER, CHARACTERS[WANDERER])


def gains(
    character: Character,
    trains: Mapping[str, float],
    amount: int,
) -> dict[str, int]:
    """Points per stat for *amount* XP earned by something that trains *trains*."""
    found = {
        stat: amount * POINTS * share * character.learns.get(stat, 1.0)
        for stat, share in trains.items()
        if stat in STATS
    }
    rest = [stat for stat in STATS if stat not in found]
    if found and character.others:
        for stat in rest:
            found[stat] = amount * POINTS * character.others / len(rest)
    return {stat: round(points) for stat, points in found.items() if round(points) > 0}


def xp_to_reach(level: int) -> int:
    """The XP from nothing to *level*, on the curve every level here uses."""
    return sum(5 * n * n + 50 * n + 100 for n in range(level))


@dataclass(frozen=True)
class StatLevel:
    stat: Stat
    level: int
    into: int
    needed: int

    @property
    def progress(self) -> float:
        return self.into / self.needed if self.needed else 0.0


def stat_levels(character: Character, points: Mapping[str, int]) -> list[StatLevel]:
    """Every stat's level: what was learned, on top of the character's start."""
    levels = []
    for key, stat in STATS.items():
        xp = points.get(key, 0) // POINTS + xp_to_reach(character.ahead.get(key, 0))
        levels.append(StatLevel(stat, *level_progress(xp)))
    return levels


def level_bonus(levels: Mapping[str, int]) -> EffectiveStats:
    """What the stats add outside adventures."""
    strength = levels.get(STRENGTH, 0) // 5
    return EffectiveStats(
        damage=strength,
        mining_power=strength,
        max_health=2 * levels.get(HEART, 0),
        luck=levels.get(LUCK, 0) // 5,
    )


BEST_LOWEST = 10


def lowest_roll(level: int) -> int:
    """The lowest number a d20 can show: one higher per three levels, up to 10."""
    return min(BEST_LOWEST, 1 + level // 3)


def spell_bonus(level: int) -> int:
    """What Magic adds to a special move in an adventure."""
    return min(5, level // 3)


__all__ = [
    "CHARACTERS",
    "STATS",
    "TRAINS",
    "WANDERER",
    "Character",
    "Stat",
    "StatLevel",
    "character_of",
    "gains",
    "level_bonus",
    "lowest_roll",
    "spell_bonus",
    "stat_levels",
    "xp_to_reach",
]

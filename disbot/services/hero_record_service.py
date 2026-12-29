"""The hero record: what a member did, and what would make their hero grow next.

Everything is read from what other features already store, the way titles are:
derived, never granted. There is no table of deeds and nothing is written here.
A record is always one member's own, in one server.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from services.adventure import library
from services.adventure.levels import HARD
from utils.characters import TRAINS, Character, Stat, StatLevel
from utils.creatures.creature import CREATURES
from utils.db import hero_record as db
from utils.fishing.fish import fish_names
from utils.mining.titles import Deeds
from utils.skill_trees import TREES, Points, spent

# Paid once per depth, so it is no way to train on purpose.
_ONCE = {"depth_record"}


@dataclass(frozen=True)
class StoryEndings:
    """How much of one story a member saw."""

    title: str
    emoji: str
    found: int
    total: int


@dataclass(frozen=True)
class Record:
    deeds: Deeds
    stories: tuple[StoryEndings, ...]  # only stories they found an ending of


@dataclass(frozen=True)
class NextPoint:
    """The level that brings the next skill point soonest."""

    stat: Stat | None  # None: a game level
    level: int  # the level to reach
    xp: int  # XP of that stat, or game XP, still to earn
    waits: bool  # the point can only be spent when the next ring opens


async def deeds(guild_id: int, user_id: int) -> Deeds:
    """The numbers a title is earned from."""
    return (await _read(guild_id, user_id))[0]


async def record(guild_id: int, user_id: int) -> Record:
    """The deeds, and the endings per story by name."""
    done, rows = await _read(guild_id, user_id)
    found: dict[str, set[str]] = {}
    for row in rows:
        if row["ending"]:
            found.setdefault(row["story"], set()).add(row["ending"])
    stories = []
    for key, endings in found.items():
        story = await library.load(key)
        if story is None:  # removed since; it still counts in the total
            continue
        seen = len(endings & set(story.endings))
        if seen:
            stories.append(
                StoryEndings(story.title, story.emoji, seen, len(story.endings)),
            )
    stories.sort(key=lambda s: (-s.found, s.title))
    return Record(done, tuple(stories))


async def _read(guild_id: int, user_id: int) -> tuple[Deeds, list[dict]]:
    rows = await db.adventures(guild_id, user_id, hard_from=HARD.key)
    counts = await db.counts(
        guild_id,
        user_id,
        fish=fish_names(),
        creatures=[creature.name for creature in CREATURES],
    )
    done = Deeds(
        adventures=sum(int(r["times"]) for r in rows),
        together=sum(int(r["together"]) for r in rows),
        hard=sum(int(r["hard"]) for r in rows),
        endings=len({(r["story"], r["ending"]) for r in rows if r["ending"]}),
        **counts,
    )
    return done, rows


def next_point(
    points: Points,
    stats: tuple[StatLevel, ...],
    character: Character,
    *,
    game_into: int,
    game_needed: int,
) -> NextPoint | None:
    """The soonest level that gives a skill point, or ``None`` when there is none
    left to get.

    "Soonest" is the fewest game XP: a stat learns at its character's speed, from
    the activity that gives it the largest share.
    """
    unlearned = sum(t.size - spent(t, points.ranks) for t in TREES.values())
    if _unspent(points) >= unlearned:
        return None

    # (the point waits, game XP to earn, the answer)
    found: list[tuple[bool, float, NextPoint]] = []

    def consider(more: Points, effort: float, stat: Stat | None, level: int, xp: int):
        if _unspent(more) <= _unspent(points):
            return
        waits = more.total <= points.total
        found.append((waits, effort, NextPoint(stat, level, xp, waits)))

    game_left = game_needed - game_into
    consider(
        replace(points, game_level=points.game_level + 1),
        game_left,
        None,
        points.game_level + 1,
        game_left,
    )
    for row in stats:
        key = row.stat.key
        share = max(
            (s.get(key, 0.0) for a, s in TRAINS.items() if a not in _ONCE),
            default=0.0,
        )
        if not share:
            continue
        left = row.needed - row.into
        consider(
            replace(points, levels={**points.levels, key: row.level + 1}),
            left / (share * character.learns.get(key, 1.0)),
            row.stat,
            row.level + 1,
            left,
        )
    if not found:
        return None
    return min(found, key=lambda item: item[:2])[2]


def _unspent(points: Points) -> int:
    """Points somebody has and has not used, whether there is room for them or not."""
    return sum(points.own(tree) for tree in TREES.values()) + points.free


__all__ = [
    "NextPoint",
    "Record",
    "StoryEndings",
    "deeds",
    "next_point",
    "record",
]

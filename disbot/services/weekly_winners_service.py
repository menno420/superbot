"""The winners of a week: who led each ranking, and who did best overall.

Off until staff choose a channel. Every Monday the cog asks who still has to
hear about last week (:func:`waiting`), gathers the winners and takes the week
(:func:`claim`) before it posts: a crash in between skips one post, never
doubles it.

A week runs from Monday to Sunday in UTC, like "This week" on the leaderboards,
and the same people are left out: whoever pressed "Hide me", and who left.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

import discord

from core.runtime.bindings import get_binding
from services import score_service
from services.rank_providers import (
    RankProvider,
    Standing,
    get_provider,
    provider_names,
)
from utils.db import scores as db

SUBSYSTEM = "leaderboard"
BINDING = "winners_channel"

POST_HOUR = 9  # UTC, on Monday: morning in Europe, and the week is over everywhere
# After this the post would be old news; the next Monday is soon enough.
_LATE_DAYS = 2
_POINTS = {1: 3, 2: 2, 3: 1}
_ON_PODIUM = 5
# Crafting is one of the games in the game level, and would count twice.
_LEFT_OUT = frozenset({"crafting"})


@dataclass(frozen=True)
class Winner:
    """First place of one ranking; more members when they are level."""

    provider: RankProvider
    user_ids: tuple[int, ...]
    text: str


@dataclass(frozen=True)
class Overall:
    """A member's place over all rankings together."""

    place: int
    user_id: int
    points: int


@dataclass(frozen=True)
class Winners:
    """Everything a post says."""

    first: tuple[Winner, ...]
    overall: tuple[Overall, ...]


def last_week(now: datetime) -> date:
    """The Monday of the week before this one."""
    today = now.astimezone(timezone.utc).date()
    return today - timedelta(days=today.weekday() + 7)


def is_time(now: datetime) -> bool:
    """Whether last week may be posted now."""
    opens = _opens(last_week(now) + timedelta(days=7))
    return opens <= now < opens + timedelta(days=_LATE_DAYS)


def next_time(now: datetime) -> datetime:
    """The next Monday morning."""
    monday = last_week(now) + timedelta(days=7)
    opens = _opens(monday)
    return opens if now < opens else _opens(monday + timedelta(days=7))


def _opens(monday: date) -> datetime:
    return datetime.combine(monday, time(POST_HOUR), tzinfo=timezone.utc)


async def load_channel_id(guild_id: int) -> int | None:
    """Where the winners go, or ``None`` when it is off."""
    return (await get_binding(guild_id, SUBSYSTEM, BINDING)).target_id


async def waiting(guild_ids: Iterable[int], now: datetime) -> list[int]:
    """The servers that did not hear about last week yet."""
    done = await db.posted_winners(last_week(now))
    return [guild_id for guild_id in guild_ids if guild_id not in done]


async def claim(guild_id: int, now: datetime) -> bool:
    """Take last week for this server; ``False`` when it is already taken."""
    return await db.claim_winners(guild_id, last_week(now))


def with_places(rows: list[Standing]) -> list[tuple[int, Standing]]:
    """Places for rows that are sorted; level members share a place."""
    placed: list[tuple[int, Standing]] = []
    for index, row in enumerate(rows):
        level = index > 0 and rows[index - 1].score == row.score
        placed.append((placed[-1][0] if level else index + 1, row))
    return placed


async def gather(
    guild: discord.Guild,
    period: str = score_service.LAST_WEEK,
) -> Winners:
    """Who won what, in the order of the leaderboard menu."""
    first: list[Winner] = []
    points: Counter[int] = Counter()
    for name in provider_names():
        provider = get_provider(name)
        if provider is None or not provider.stat or name in _LEFT_OUT:
            continue
        placed = with_places(await provider.standings(guild, period=period))
        for place, row in placed:
            points[row.user_id] += _POINTS.get(place, 0)
        best = [row for place, row in placed if place == 1]
        if best:
            first.append(
                Winner(provider, tuple(r.user_id for r in best), best[0].text),
            )
    ranked = sorted(
        ((user_id, total) for user_id, total in points.items() if total),
        key=lambda item: (-item[1], item[0]),
    )
    placed = with_places([Standing(u, total, "", "") for u, total in ranked])
    return Winners(
        tuple(first),
        tuple(Overall(p, r.user_id, r.score) for p, r in placed[:_ON_PODIUM]),
    )


__all__ = [
    "BINDING",
    "POST_HOUR",
    "SUBSYSTEM",
    "Overall",
    "Winner",
    "Winners",
    "claim",
    "gather",
    "is_time",
    "last_week",
    "load_channel_id",
    "next_time",
    "waiting",
    "with_places",
]

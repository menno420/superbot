"""The scorebook: the one place where everything members score is counted.

A feature calls :func:`add` when something was achieved: a fish caught, a shift
worked, a quiz question answered right. Every ranking that needs a period
("this week") or a detail ("only pike") reads it back from here, so a new
feature gets those rankings by reporting its score and nothing more.

Only things that go up belong here. Spending coins or selling ore never lowers
a score, which is the whole difference with a balance or an inventory.

Inside a workflow, pass its ``conn``: the score then commits together with what
earned it. Without ``conn`` a failure is logged and swallowed, because the
member's action has already happened.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

from utils.db import scores as db

if TYPE_CHECKING:
    import asyncpg

logger = logging.getLogger("bot.score_service")

# The stats (the ``stat`` column) and what their detail is.
XP = "xp"
MESSAGES = "messages"
JOBS = "jobs"  # the job
COINS = "coins"  # coins earned, never the balance
ORES = "ores"  # the ore
FISH = "fish"  # the species
CREATURES = "creatures"  # the creature
BATTLES = "battles"
EGGS = "eggs"
GAME_XP = "game_xp"  # the game
DEATHMATCH = "deathmatch"
RPS = "rps"
COUNTS = "counts"
KARMA = "karma"
QUIZ = "quiz"  # the topic

# Periods a ranking can be about.
WEEK = "week"
MONTH = "month"
ALL_TIME = "all"
PERIODS = (WEEK, MONTH, ALL_TIME)
LAST_WEEK = "last_week"  # the week before this one; for the weekly winners

# "Hide me" on the leaderboards themselves; a stat may add its own subsystem.
HIDE_EVERYWHERE = "leaderboard"

_KEEP_DAYS = 400
_MAX_DETAILS = 24  # a Discord menu holds 25, one is "all of them"

# Coins that were worked for. Bets, gifts, refunds and staff grants would let
# two friends (or one admin) make up any score they like.
_EARNED = ("work:", "daily", "mining:sell", "farm:collect")


def score_day() -> date:
    return datetime.now(timezone.utc).date()


def since(period: str, today: date | None = None) -> date | None:
    """First day of the period: weeks start on Monday, days are UTC."""
    today = today or score_day()
    if period == WEEK:
        return today - timedelta(days=today.weekday())
    if period == LAST_WEEK:
        return today - timedelta(days=today.weekday() + 7)
    if period == MONTH:
        return today.replace(day=1)
    return None


def until(period: str, today: date | None = None) -> date | None:
    """The first day after the period; ``None`` when it is still going on."""
    return since(WEEK, today) if period == LAST_WEEK else None


def is_earned(reason: str) -> bool:
    """Whether coins with this reason count as earned."""
    return reason.startswith(_EARNED)


async def add(
    guild_id: int,
    user_id: int,
    stat: str,
    amount: int = 1,
    *,
    detail: str = "",
    day: date | None = None,
    conn: asyncpg.Connection | None = None,
) -> None:
    """Count ``amount`` for a member. Nothing to add is not an error."""
    if amount <= 0 or not guild_id:
        return
    if conn is not None:
        await db.add(
            guild_id, user_id, stat, detail, amount, day or score_day(), conn=conn
        )
        return
    try:
        await db.add(guild_id, user_id, stat, detail, amount, day or score_day())
    except Exception:  # noqa: BLE001 — the action itself is already done
        logger.warning("scorebook: %s was not counted", stat, exc_info=True)


async def reset_member(
    guild_id: int, user_id: int, *stats: str, conn: asyncpg.Connection | None = None
) -> None:
    """Take a member off these boards, when staff reset what they are about."""
    await db.delete_for_member(guild_id, user_id, list(stats), conn=conn)


async def ranking(
    guild_id: int,
    stat: str,
    *,
    detail: str | None = None,
    period: str = ALL_TIME,
) -> list[tuple[int, int]]:
    """``[(user_id, amount)]``, highest first, hidden members included."""
    return await db.ranking(guild_id, stat, detail, since(period), until(period))


async def amounts(
    guild_id: int,
    stat: str,
    user_ids: list[int],
    since: date,
    *,
    detail: str | None = None,
    conn: asyncpg.Connection | None = None,
) -> dict[int, int]:
    """``{user_id: amount}`` for these members, from a day on (UTC)."""
    return await db.amounts(guild_id, stat, detail, user_ids, since, conn=conn)


async def details(guild_id: int, stat: str) -> list[str]:
    """The details of a stat that somebody here has scored on."""
    return await db.details(guild_id, stat, _MAX_DETAILS)


async def hidden_members(guild_id: int, *subsystems: str) -> set[int]:
    """Who must not appear on a board (about these subsystems).

    A failure is raised on purpose: a board that cannot tell who is hidden must
    not be shown.
    """
    return await db.hidden_members(guild_id, [HIDE_EVERYWHERE, *subsystems])


async def top_shown(
    guild_id: int,
    fetch: Callable[[int], Awaitable[list[tuple[Any, ...]]]],
    limit: int = 10,
) -> list[tuple[Any, ...]]:
    """The first rows without hidden members, for a feature's own small board.

    ``fetch`` gets how many rows to read; each row starts with the member's id.
    A member can have several rows (one per fish), so it reads on until there
    are enough or there is nothing more.
    """
    hidden = await hidden_members(guild_id)
    count = limit + len(hidden)
    while True:
        rows = await fetch(count)
        shown = [row for row in rows if row[0] not in hidden]
        if len(shown) >= limit or len(rows) < count:
            return shown[:limit]
        count *= 4


async def forget_old_days() -> None:
    """Drop days no period needs any more; totals stay."""
    await db.delete_days_before(score_day() - timedelta(days=_KEEP_DAYS))


__all__ = [
    "ALL_TIME",
    "BATTLES",
    "COINS",
    "COUNTS",
    "CREATURES",
    "DEATHMATCH",
    "EGGS",
    "FISH",
    "GAME_XP",
    "HIDE_EVERYWHERE",
    "JOBS",
    "KARMA",
    "LAST_WEEK",
    "MESSAGES",
    "MONTH",
    "ORES",
    "PERIODS",
    "QUIZ",
    "RPS",
    "WEEK",
    "XP",
    "add",
    "amounts",
    "details",
    "forget_old_days",
    "hidden_members",
    "is_earned",
    "ranking",
    "reset_member",
    "score_day",
    "since",
    "top_shown",
    "until",
]

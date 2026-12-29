"""Planned quizzes — the write boundary for ``quiz_plans``.

A plan says which quiz starts where and when, and how often again. The cog asks
every few seconds what is due (:func:`due`), claims it (:func:`claim`) and only
then posts the invitation: a crash in between skips one quiz, never doubles it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from services import community_quiz_service
from services.quiz import community, topics
from services.quiz.match import MODES
from services.quiz_service import QuizError
from utils.db import quiz as db
from utils.duration import parse_duration

MAX_PLANS = 10  # per server
MIN_DELAY = 60
MIN_EVERY = 30 * 60
MIN_JOIN, MAX_JOIN = 30, 30 * 60
DEFAULT_JOIN = 2 * 60
# How late a quiz may still start, after a restart or when the channel is busy.
MAX_LATE = timedelta(minutes=30)


@dataclass(frozen=True)
class Plan:
    """One planned quiz."""

    id: int
    guild_id: int
    channel_id: int
    created_by: int
    topic: str
    mode: str
    length: int
    difficulty: int | None  # the level (services.quiz.levels); None is Normal
    join_seconds: int
    next_at: datetime
    every_seconds: int | None
    problem: str = ""


@dataclass(frozen=True)
class When:
    """What staff typed in the form, checked."""

    delay: int
    every: int | None
    join: int


def read_when(delay: str, every: str, join: str) -> When:
    """Read the three times of the form (raises QuizError)."""
    delay_s = _read(delay, "Starts after")
    every_s = _read(every, "Repeat every") if every.strip() else None
    join_s = _read(join, "Time to join") if join.strip() else DEFAULT_JOIN
    if delay_s < MIN_DELAY:
        raise QuizError("A planned quiz starts after one minute at the earliest.")
    if every_s is not None and every_s < MIN_EVERY:
        raise QuizError("A quiz can repeat every 30 minutes at most.")
    if not MIN_JOIN <= join_s <= MAX_JOIN:
        raise QuizError("Time to join is between 30 seconds and 30 minutes.")
    if every_s is not None and every_s <= join_s:
        raise QuizError("Time to join must be shorter than the time between quizzes.")
    return When(delay_s, every_s, join_s)


def _read(text: str, field: str) -> int:
    seconds = parse_duration(text)
    if seconds is None:
        raise QuizError(
            f"**{field}**: I can't read “{text.strip()[:30]}”. "
            "Write it like `30m`, `2h`, `1d` or `1h30m`.",
        )
    return seconds


async def add(
    *,
    guild_id: int,
    channel_id: int,
    created_by: int,
    topic: str,
    mode: str,
    length: int,
    difficulty: int | None,
    when: When,
) -> Plan:
    """Store a plan (raises QuizError)."""
    if mode not in MODES or not MODES[mode].group:
        raise QuizError("That game mode is for playing alone.")
    if community.is_community(topic):
        if MODES[mode].endless:
            raise QuizError("A community quiz has no endless run.")
        try:
            await community_quiz_service.check_approved(guild_id, topic)
        except community_quiz_service.CommunityError as exc:
            raise QuizError(str(exc)) from exc
    elif topic != topics.MIXED and topic not in topics.TOPICS:
        raise QuizError("I have no quiz about that.")
    row = await db.add_plan(
        guild_id=guild_id,
        channel_id=channel_id,
        created_by=created_by,
        topic=topic,
        mode=mode,
        length=length,
        difficulty=difficulty,
        join_seconds=when.join,
        next_at=_now() + timedelta(seconds=when.delay),
        every_seconds=when.every,
        limit=MAX_PLANS,
    )
    if row is None:
        raise QuizError(
            f"There are {MAX_PLANS} planned quizzes already. Remove one first.",
        )
    return _plan(row)


async def for_guild(guild_id: int) -> list[Plan]:
    """The plans of a server, the next one first."""
    return [_plan(row) for row in await db.plans(guild_id)]


async def remove(guild_id: int, plan_id: int) -> bool:
    return await db.remove_plan(guild_id, plan_id)


async def due() -> list[Plan]:
    """Every plan whose moment has come."""
    return [_plan(row) for row in await db.due_plans(_now())]


async def claim(plan: Plan) -> bool:
    """Take this moment of the plan; ``False`` when it is already taken."""
    return await db.claim_plan(
        plan.id, plan.next_at, following(plan.next_at, plan.every_seconds, _now())
    )


async def note_problem(plan: Plan, problem: str) -> None:
    """Remember why a repeating quiz did not start ("" = it did)."""
    if plan.every_seconds is not None and problem != plan.problem:
        await db.set_plan_problem(plan.id, problem[:300])


def is_too_late(plan: Plan) -> bool:
    return _now() - plan.next_at > MAX_LATE


def following(
    moment: datetime,
    every_seconds: int | None,
    now: datetime,
) -> datetime | None:
    """The next moment after ``now`` in the same rhythm; missed ones are skipped."""
    if every_seconds is None:
        return None
    step = timedelta(seconds=every_seconds)
    missed = max(0, (now - moment) // step)
    return moment + step * (missed + 1)


def _plan(row: dict[str, Any]) -> Plan:
    return Plan(**{name: row[name] for name in Plan.__dataclass_fields__})


def _now() -> datetime:
    return datetime.now(tz=timezone.utc)


__all__ = [
    "MAX_PLANS",
    "Plan",
    "When",
    "add",
    "claim",
    "due",
    "following",
    "for_guild",
    "is_too_late",
    "note_problem",
    "read_when",
    "remove",
]

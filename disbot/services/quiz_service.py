"""Quizzes — the write boundary for ``quiz_matches``, ``quiz_results`` and
``quiz_scores``, and the reads the menus need.

A match itself lives in memory (:class:`services.quiz.match.Match`): it lasts a
few minutes and nothing is at stake, so a restart cancels it (ADR-002). What
must not happen is a result that counts twice; :func:`record_group` therefore
only writes when it moves the row out of ``running``, in the same transaction.
"""

from __future__ import annotations

import logging
import random
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from core.runtime import usage
from services import community_quiz_service, game_xp_service, score_service
from services.game_xp_service import GameXpAward
from services.quiz import community, topics
from services.quiz.config import SUBSYSTEM, QuizPolicy, questions_needed
from services.quiz.levels import NORMAL, Level, level_of
from services.quiz.match import MODES, TRIVIA, Match, Mode
from services.quiz.questions import RoundQuestion, draw
from utils.db import pool
from utils.db import quiz as db

if TYPE_CHECKING:
    from collections.abc import Sequence

    import asyncpg

    from services.quiz.questions import Question

logger = logging.getLogger("bot.services.quiz")

_REMEMBERED_QUIZZES = 8  # questions of a member's last quizzes are avoided
_MIN_CORRECT_FOR_XP = 3


class QuizError(ValueError):
    """A request that cannot be carried out; the message is user-facing."""


@dataclass(frozen=True)
class Rank:
    """One line of the leaderboard."""

    user_id: int
    points: int
    correct: int
    asked: int


@dataclass(frozen=True)
class Profile:
    """A member's own page."""

    quizzes: int
    group_quizzes: int
    wins: int
    best_streak: int
    points: int
    runs: dict[int, int]  # the longest endless run, by level
    topics: tuple[tuple[str, int, int], ...]  # (topic, asked, correct)


async def prepare(
    guild_id: int,
    user_ids: list[int],
    *,
    policy: QuizPolicy,
    mode: Mode,
    topic: str,
    length: int,
    level: Level = NORMAL,
    channel: object = None,
) -> list[RoundQuestion]:
    """Draw the questions of one match, new ones for these members first."""
    if community.is_community(topic):
        return await _prepare_community(
            guild_id,
            policy=policy,
            mode=mode,
            topic=topic,
            length=length,
            channel=channel,
        )
    if topic != topics.MIXED and topic not in policy.topics:
        raise QuizError(f"{topics.label(topic)} is turned off in this server.")
    try:
        avoid = frozenset(
            await db.recent_question_ids(guild_id, user_ids, _REMEMBERED_QUIZZES),
        )
    except Exception:  # noqa: BLE001 — a repeated question beats no quiz
        logger.warning("quiz: could not read recent questions", exc_info=True)
        avoid = frozenset()
    if mode.endless:
        drawn = topics.draw_run(
            topic,
            allowed=policy.topics,
            difficulties=level.difficulties,
            avoid=avoid,
        )
    else:
        drawn = topics.draw_for(
            topic,
            questions_needed(mode, length),
            allowed=policy.topics,
            difficulties=level.difficulties,
            avoid=avoid,
        )
    if not drawn:
        raise QuizError("There are no questions for that choice right now.")
    return drawn


async def check_community(
    guild_id: int,
    *,
    policy: QuizPolicy,
    mode: Mode,
    topic: str,
    channel: object,
) -> tuple[Question, ...]:
    """The questions of a community quiz, or why it can't be played like this."""
    if mode.endless or mode.key == TRIVIA.key:
        raise QuizError(f"A community quiz has no {mode.label.lower()}.")
    try:
        return await community_quiz_service.playable(
            guild_id,
            topic,
            channels=policy.community_channels,
            channel=channel,
        )
    except community_quiz_service.CommunityError as exc:
        raise QuizError(str(exc)) from exc


async def check_unchanged(
    guild_id: int,
    *,
    policy: QuizPolicy,
    topic: str,
    channel: object,
    asked: Sequence[Question],
) -> None:
    """Before kept questions are played again: staff still approve these ones."""
    approved = await check_community(
        guild_id,
        policy=policy,
        mode=MODES["practice"],
        topic=topic,
        channel=channel,
    )
    if not set(asked) <= set(approved):
        raise QuizError("This quiz was changed, so these can't be practised.")


async def _prepare_community(
    guild_id: int,
    *,
    policy: QuizPolicy,
    mode: Mode,
    topic: str,
    length: int,
    channel: object,
) -> list[RoundQuestion]:
    pool_ = await check_community(
        guild_id,
        policy=policy,
        mode=mode,
        topic=topic,
        channel=channel,
    )
    rng = random.Random()  # noqa: S311 — a game, not a secret
    return draw(pool_, questions_needed(mode, length), rng=rng)


async def saved_level(guild_id: int, user_id: int) -> Level:
    """The level this member chose last; Normal when there is none."""
    try:
        return level_of(await db.level(guild_id, user_id))
    except Exception:  # noqa: BLE001 — a quiz on Normal beats no quiz
        logger.warning("quiz: could not read a saved level", exc_info=True)
        return NORMAL


async def best_runs(guild_id: int, user_id: int) -> dict[int, int]:
    """A member's longest endless run alone, by level."""
    rows = await db.best_runs(guild_id, user_id)
    return {int(row["level"]): int(row["correct"]) for row in rows}


async def save_level(guild_id: int, user_id: int, level: Level) -> None:
    """Remember a member's choice; when that fails the quiz still starts."""
    try:
        await db.set_level(guild_id, user_id, level.key)
    except Exception:  # noqa: BLE001 — see above
        logger.warning("quiz: could not save a level", exc_info=True)


async def start_group(
    *,
    guild_id: int,
    channel_id: int,
    host_id: int,
    mode: Mode,
    topic: str,
    level: Level = NORMAL,
) -> int:
    """Register a group quiz before its message is posted; return its number."""
    return await db.start(
        guild_id=guild_id,
        channel_id=channel_id,
        host_id=host_id,
        mode=mode.key,
        topic=topic,
        level=level.key,
    )


async def attach_message(match_id: int, message_id: int) -> None:
    await db.set_message(match_id, message_id)


async def cancel(match_id: int) -> bool:
    """End a group quiz without results."""
    return await db.cancel(match_id)


async def cancel_cut_off() -> list[dict[str, Any]]:
    """At boot: cancel every quiz the restart ended."""
    return await db.cancel_all_running()


async def record_group(match_id: int, guild_id: int, match: Match) -> list[GameXpAward]:
    """Store a finished group quiz; nothing happens when it already ended."""
    async with pool.transaction() as conn:
        if not await db.finish(match_id, _asked_ids(match), conn=conn):
            return []
        awards = (
            []
            if _is_community(match)
            else await _write_results(match_id, guild_id, match, conn)
        )
    usage.committed(guild_id, "game.quiz.group", receipt=match_id)
    await _announce(awards)
    return awards


async def record_solo(guild_id: int, topic: str, match: Match) -> list[GameXpAward]:
    """Store a finished solo quiz (practice is never stored)."""
    # A community quiz stores nothing: its maker knows the answers.
    if not match.mode.counts or not match.asked or _is_community(match):
        return []
    user_id = next(iter(match.players))
    async with pool.transaction() as conn:
        match_id = await db.insert_finished(
            guild_id=guild_id,
            host_id=user_id,
            mode=match.mode.key,
            topic=topic,
            level=match.level.key,
            question_ids=_asked_ids(match),
            conn=conn,
        )
        awards = await _write_results(match_id, guild_id, match, conn)
    usage.committed(guild_id, "game.quiz.solo", receipt=match_id)
    await _announce(awards)
    return awards


def _is_community(match: Match) -> bool:
    return any(community.is_community(q.question.topic) for q in match.questions)


def _asked_ids(match: Match) -> list[str]:
    return [q.question.id for q in match.questions[: match.asked]]


async def _write_results(
    match_id: int,
    guild_id: int,
    match: Match,
    conn: asyncpg.Connection,
) -> list[GameXpAward]:
    winners = {player.user_id for player in match.winners()}
    awards: list[GameXpAward] = []
    # One fixed order, so two quizzes that end together cannot lock each other.
    for standing in sorted(match.standings(), key=lambda s: s.player.user_id):
        player = standing.player
        await db.add_result(
            match_id=match_id,
            guild_id=guild_id,
            user_id=player.user_id,
            place=standing.place,
            players=len(match.players),
            won=player.user_id in winners,
            points=player.points,
            asked=player.asked,
            correct=player.correct,
            best_streak=player.best_streak,
            conn=conn,
        )
        for topic, (asked, correct) in sorted(player.by_topic.items()):
            await db.add_score(
                guild_id,
                player.user_id,
                topic,
                asked,
                correct,
                correct * match.level.points,
                conn=conn,
            )
            await score_service.add(
                guild_id,
                player.user_id,
                score_service.QUIZ,
                correct * match.level.points,
                detail=topic,
                conn=conn,
            )
        if player.correct >= _MIN_CORRECT_FOR_XP:
            award = await game_xp_service.award(
                guild_id,
                player.user_id,
                game=game_xp_service.GAME_QUIZ,
                action="quiz",
                depth=player.correct,
                conn=conn,
            )
            if award is not None:
                awards.append(award)
    return awards


async def _announce(awards: list[GameXpAward]) -> None:
    for award in awards:
        try:
            await game_xp_service.emit_award_events(award)
        except Exception:  # noqa: BLE001 — the result itself is stored
            logger.warning("quiz: XP event failed", exc_info=True)


async def leaderboard(
    guild_id: int,
    topic: str | None = None,
    limit: int = 10,
) -> list[Rank]:
    hidden = await score_service.hidden_members(guild_id)
    return [
        Rank(int(r["user_id"]), int(r["points"]), int(r["correct"]), int(r["asked"]))
        for r in await db.top(guild_id, topic, limit + len(hidden))
        if r["user_id"] not in hidden
    ][:limit]


async def profile(guild_id: int, user_id: int) -> Profile:
    row = await db.summary(guild_id, user_id)
    scores = await db.scores(guild_id, user_id)
    return Profile(
        quizzes=int(row.get("quizzes") or 0),
        group_quizzes=int(row.get("group_quizzes") or 0),
        wins=int(row.get("wins") or 0),
        best_streak=int(row.get("best_streak") or 0),
        runs=await best_runs(guild_id, user_id),
        points=sum(int(r["points"]) for r in scores),
        topics=tuple(
            (str(r["topic"]), int(r["asked"]), int(r["correct"])) for r in scores
        ),
    )


__all__ = [
    "SUBSYSTEM",
    "Profile",
    "QuizError",
    "Rank",
    "attach_message",
    "best_runs",
    "cancel",
    "cancel_cut_off",
    "leaderboard",
    "prepare",
    "profile",
    "record_group",
    "record_solo",
    "save_level",
    "saved_level",
    "start_group",
]

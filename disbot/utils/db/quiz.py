"""CRUD primitives for ``quiz_matches`` / ``quiz_results`` / ``quiz_scores``
(migration 114), ``quiz_plans`` (migration 115) and ``quiz_levels`` (118).

The write boundaries are ``services/quiz_service.py`` and, for the plans,
``services/quiz_plan_service.py``. Pure SQL, no business logic.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Any

from utils.db import pool

if TYPE_CHECKING:
    import asyncpg


async def start(
    *,
    guild_id: int,
    channel_id: int,
    host_id: int,
    mode: str,
    topic: str,
    level: int,
) -> int:
    """Insert a running group quiz (no message yet); return its id."""
    row = await pool.fetchone(
        """
        INSERT INTO quiz_matches (guild_id, channel_id, host_id, mode, topic, level)
        VALUES ($1, $2, $3, $4, $5, $6) RETURNING id
        """,
        (guild_id, channel_id, host_id, mode, topic, level),
    )
    if row is None:  # INSERT … RETURNING always yields a row
        raise RuntimeError("quiz insert returned no row")
    return int(row["id"])


async def set_message(match_id: int, message_id: int) -> None:
    await pool.execute(
        "UPDATE quiz_matches SET message_id=$2 WHERE id=$1",
        (match_id, message_id),
    )


async def cancel(match_id: int) -> bool:
    """Running → cancelled, once."""
    row = await pool.fetchone(
        """
        UPDATE quiz_matches SET status='cancelled', ended_at=NOW()
         WHERE id=$1 AND status='running' RETURNING id
        """,
        (match_id,),
    )
    return row is not None


async def cancel_all_running() -> list[dict[str, Any]]:
    """Cancel what a restart cut off; return the messages to correct."""
    return await pool.fetchall(
        """
        UPDATE quiz_matches SET status='cancelled', ended_at=NOW()
         WHERE status='running'
        RETURNING id, guild_id, channel_id, message_id
        """,
    )


async def finish(
    match_id: int,
    question_ids: Sequence[str],
    *,
    conn: asyncpg.Connection,
) -> bool:
    """Running → finished, once; ``False`` when it already ended."""
    row = await pool.fetchone(
        """
        UPDATE quiz_matches
           SET status='finished', ended_at=NOW(), question_ids=$2::text[]
         WHERE id=$1 AND status='running' RETURNING id
        """,
        (match_id, list(question_ids)),
        conn=conn,
    )
    return row is not None


async def insert_finished(
    *,
    guild_id: int,
    host_id: int,
    mode: str,
    topic: str,
    level: int,
    question_ids: Sequence[str],
    conn: asyncpg.Connection,
) -> int:
    """Insert a solo quiz that is already done."""
    row = await pool.fetchone(
        """
        INSERT INTO quiz_matches
            (guild_id, host_id, mode, topic, question_ids, level, status, ended_at)
        VALUES ($1, $2, $3, $4, $5::text[], $6, 'finished', NOW()) RETURNING id
        """,
        (guild_id, host_id, mode, topic, list(question_ids), level),
        conn=conn,
    )
    if row is None:  # INSERT … RETURNING always yields a row
        raise RuntimeError("quiz insert returned no row")
    return int(row["id"])


async def add_result(
    *,
    match_id: int,
    guild_id: int,
    user_id: int,
    place: int,
    players: int,
    won: bool,
    points: int,
    asked: int,
    correct: int,
    best_streak: int,
    conn: asyncpg.Connection,
) -> None:
    await pool.execute(
        """
        INSERT INTO quiz_results
            (match_id, guild_id, user_id, place, players, won, points, asked,
             correct, best_streak)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
        """,
        (
            match_id,
            guild_id,
            user_id,
            place,
            players,
            won,
            points,
            asked,
            correct,
            best_streak,
        ),
        conn=conn,
    )


async def add_score(
    guild_id: int,
    user_id: int,
    topic: str,
    asked: int,
    correct: int,
    points: int,
    *,
    conn: asyncpg.Connection,
) -> None:
    await pool.execute(
        """
        INSERT INTO quiz_scores (guild_id, user_id, topic, asked, correct, points)
        VALUES ($1, $2, $3, $4, $5, $6)
        ON CONFLICT (guild_id, user_id, topic) DO UPDATE SET
            asked = quiz_scores.asked + EXCLUDED.asked,
            correct = quiz_scores.correct + EXCLUDED.correct,
            points = quiz_scores.points + EXCLUDED.points
        """,
        (guild_id, user_id, topic, asked, correct, points),
        conn=conn,
    )


async def recent_question_ids(
    guild_id: int,
    user_ids: Sequence[int],
    matches: int,
) -> list[str]:
    """What these members were asked in their latest quizzes here.

    A trivia is one question, so many more of those are remembered, next to the
    quizzes and not instead of them.
    """
    rows = await pool.fetchall(
        """
        SELECT DISTINCT unnest(m.question_ids) AS question_id
          FROM quiz_matches m
         WHERE m.id IN (
            SELECT match_id FROM (
                SELECT r.match_id, q.mode, ROW_NUMBER() OVER (
                    PARTITION BY r.user_id, q.mode = 'trivia'
                    ORDER BY r.match_id DESC) AS nth
                  FROM quiz_results r JOIN quiz_matches q ON q.id = r.match_id
                 WHERE r.guild_id=$1 AND r.user_id = ANY($2::bigint[])
            ) latest
             WHERE nth <= CASE WHEN mode = 'trivia' THEN $3 * 10 ELSE $3 END
         )
        """,
        (guild_id, list(user_ids), matches),
    )
    return [str(row["question_id"]) for row in rows]


async def top(guild_id: int, topic: str | None, limit: int) -> list[dict[str, Any]]:
    """Most points first, about one topic or all of them."""
    return await pool.fetchall(
        """
        SELECT user_id, SUM(points)::bigint AS points,
               SUM(correct)::bigint AS correct, SUM(asked)::bigint AS asked
          FROM quiz_scores
         WHERE guild_id=$1 AND ($2::text IS NULL OR topic=$2)
         GROUP BY user_id
        HAVING SUM(points) > 0
         ORDER BY points DESC, asked, user_id
         LIMIT $3
        """,
        (guild_id, topic, limit),
    )


async def scores(guild_id: int, user_id: int) -> list[dict[str, Any]]:
    """A member's totals per topic."""
    return await pool.fetchall(
        """
        SELECT topic, asked, correct, points FROM quiz_scores
         WHERE guild_id=$1 AND user_id=$2 ORDER BY points DESC, topic
        """,
        (guild_id, user_id),
    )


async def level(guild_id: int, user_id: int) -> int | None:
    """The level a member chose last."""
    row = await pool.fetchone(
        "SELECT level FROM quiz_levels WHERE guild_id=$1 AND user_id=$2",
        (guild_id, user_id),
    )
    return int(row["level"]) if row else None


async def set_level(guild_id: int, user_id: int, level: int) -> None:
    await pool.execute(
        """
        INSERT INTO quiz_levels (guild_id, user_id, level) VALUES ($1, $2, $3)
        ON CONFLICT (guild_id, user_id) DO UPDATE SET level = EXCLUDED.level
        """,
        (guild_id, user_id, level),
    )


async def best_runs(guild_id: int, user_id: int | None = None) -> list[dict[str, Any]]:
    """The longest endless run per member and level. Only runs alone count: with
    others it also depends on how long they hold out.
    """
    return await pool.fetchall(
        """
        SELECT r.user_id, m.level, MAX(r.correct) AS correct
          FROM quiz_results r JOIN quiz_matches m ON m.id = r.match_id
         WHERE r.guild_id=$1 AND ($2::bigint IS NULL OR r.user_id=$2)
           AND r.players = 1 AND m.mode = 'survival' AND m.level IS NOT NULL
         GROUP BY r.user_id, m.level
        HAVING MAX(r.correct) > 0
        """,
        (guild_id, user_id),
    )


async def summary(guild_id: int, user_id: int) -> dict[str, Any]:
    """How many quizzes a member finished and won, and their best streak.

    One trivia question is not a quiz.
    """
    row = await pool.fetchone(
        """
        SELECT COUNT(*) AS quizzes,
               COUNT(*) FILTER (WHERE players > 1) AS group_quizzes,
               COUNT(*) FILTER (WHERE won) AS wins,
               COALESCE(MAX(best_streak), 0) AS best_streak
          FROM quiz_results r JOIN quiz_matches m ON m.id = r.match_id
         WHERE r.guild_id=$1 AND r.user_id=$2 AND m.mode <> 'trivia'
        """,
        (guild_id, user_id),
    )
    return dict(row) if row else {}


async def add_plan(
    *,
    guild_id: int,
    channel_id: int,
    created_by: int,
    topic: str,
    mode: str,
    length: int,
    difficulty: int | None,
    join_seconds: int,
    next_at: datetime,
    every_seconds: int | None,
    limit: int,
) -> dict[str, Any] | None:
    """Insert a plan; ``None`` when the guild has ``limit`` of them already."""
    row = await pool.fetchone(
        """
        INSERT INTO quiz_plans
            (guild_id, channel_id, created_by, topic, mode, length, difficulty,
             join_seconds, next_at, every_seconds)
        SELECT $1, $2, $3, $4, $5, $6, $7::smallint, $8, $9, $10::integer
         WHERE (SELECT COUNT(*) FROM quiz_plans WHERE guild_id=$1) < $11
        RETURNING *
        """,
        (
            guild_id,
            channel_id,
            created_by,
            topic,
            mode,
            length,
            difficulty,
            join_seconds,
            next_at,
            every_seconds,
            limit,
        ),
    )
    return dict(row) if row else None


async def plans(guild_id: int) -> list[dict[str, Any]]:
    return await pool.fetchall(
        "SELECT * FROM quiz_plans WHERE guild_id=$1 ORDER BY next_at, id",
        (guild_id,),
    )


async def due_plans(now: datetime) -> list[dict[str, Any]]:
    return await pool.fetchall(
        "SELECT * FROM quiz_plans WHERE next_at <= $1 ORDER BY next_at, id LIMIT 200",
        (now,),
    )


async def claim_plan(
    plan_id: int,
    moment: datetime,
    following: datetime | None,
) -> bool:
    """Move a plan on (or delete it), only if ``moment`` is still its next one."""
    if following is None:
        row = await pool.fetchone(
            "DELETE FROM quiz_plans WHERE id=$1 AND next_at=$2 RETURNING id",
            (plan_id, moment),
        )
    else:
        row = await pool.fetchone(
            "UPDATE quiz_plans SET next_at=$3 WHERE id=$1 AND next_at=$2 RETURNING id",
            (plan_id, moment, following),
        )
    return row is not None


async def set_plan_problem(plan_id: int, problem: str) -> None:
    await pool.execute(
        "UPDATE quiz_plans SET problem=$2 WHERE id=$1",
        (plan_id, problem),
    )


async def remove_plan(guild_id: int, plan_id: int) -> bool:
    row = await pool.fetchone(
        "DELETE FROM quiz_plans WHERE guild_id=$1 AND id=$2 RETURNING id",
        (guild_id, plan_id),
    )
    return row is not None


async def delete_for_guild(guild_id: int) -> int:
    """Drop every quiz, result, score and plan of a departed guild."""
    rows = await pool.fetchall(
        "DELETE FROM quiz_matches WHERE guild_id=$1 RETURNING id",
        (guild_id,),
    )
    await pool.execute("DELETE FROM quiz_scores WHERE guild_id=$1", (guild_id,))
    await pool.execute("DELETE FROM quiz_plans WHERE guild_id=$1", (guild_id,))
    await pool.execute("DELETE FROM quiz_levels WHERE guild_id=$1", (guild_id,))
    return len(rows)

"""CRUD primitives for ``community_quizzes`` and their questions (migration 142).

Every read and write names the server. The write boundary is
``services/community_quiz_service.py``. Pure SQL, no business logic.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from utils.db import pool

if TYPE_CHECKING:
    import asyncpg


async def add(guild_id: int, author_id: int, title: str, limit: int) -> int | None:
    """A new empty quiz; ``None`` when the server keeps ``limit`` already."""
    row = await pool.fetchone(
        """
        INSERT INTO community_quizzes (guild_id, author_id, title)
        SELECT $1, $2, $3
         WHERE (SELECT COUNT(*) FROM community_quizzes WHERE guild_id=$1) < $4
        RETURNING id
        """,
        (guild_id, author_id, title, limit),
    )
    return int(row["id"]) if row else None


async def of_guild(guild_id: int) -> list[dict[str, Any]]:
    """Every quiz of a server with its number of questions, oldest first."""
    return await pool.fetchall(
        """
        SELECT q.id, q.guild_id, q.author_id, q.title, q.status, q.revision,
               (SELECT COUNT(*) FROM community_quiz_questions i
                 WHERE i.quiz_id = q.id) AS count
          FROM community_quizzes q
         WHERE q.guild_id=$1
         ORDER BY q.id
        """,
        (guild_id,),
    )


async def rows(guild_id: int, quiz_id: int) -> list[dict[str, Any]]:
    """One quiz and its questions in one read, so they belong together.

    One row per question; a quiz without any gives one row with ``item_id`` null.
    """
    return await pool.fetchall(
        """
        SELECT q.id, q.guild_id, q.author_id, q.title, q.status, q.revision,
               i.id AS item_id, i.prompt, i.answer, i.wrong
          FROM community_quizzes q
          LEFT JOIN community_quiz_questions i ON i.quiz_id = q.id
         WHERE q.guild_id=$1 AND q.id=$2
         ORDER BY i.id
        """,
        (guild_id, quiz_id),
    )


async def reopen(
    guild_id: int,
    quiz_id: int,
    author_id: int,
    *,
    conn: asyncpg.Connection,
) -> bool:
    """Back to draft before an edit; also locks the quiz until the edit is done."""
    row = await pool.fetchone(
        """
        UPDATE community_quizzes
           SET status='draft', revision=revision+1, decided_by=NULL
         WHERE guild_id=$1 AND id=$2 AND author_id=$3
        RETURNING id
        """,
        (guild_id, quiz_id, author_id),
        conn=conn,
    )
    return row is not None


async def set_title(quiz_id: int, title: str, *, conn: asyncpg.Connection) -> None:
    await pool.execute(
        "UPDATE community_quizzes SET title=$2 WHERE id=$1",
        (quiz_id, title),
        conn=conn,
    )


async def add_item(
    quiz_id: int,
    prompt: str,
    answer: str,
    wrong: Sequence[str],
    limit: int,
    *,
    conn: asyncpg.Connection,
) -> bool:
    row = await pool.fetchone(
        """
        INSERT INTO community_quiz_questions (quiz_id, prompt, answer, wrong)
        SELECT $1, $2, $3, $4::text[]
         WHERE (SELECT COUNT(*) FROM community_quiz_questions
                 WHERE quiz_id=$1) < $5
        RETURNING id
        """,
        (quiz_id, prompt, answer, list(wrong), limit),
        conn=conn,
    )
    return row is not None


async def set_item(
    quiz_id: int,
    item_id: int,
    prompt: str,
    answer: str,
    wrong: Sequence[str],
    *,
    conn: asyncpg.Connection,
) -> bool:
    row = await pool.fetchone(
        """
        UPDATE community_quiz_questions SET prompt=$3, answer=$4, wrong=$5::text[]
         WHERE quiz_id=$1 AND id=$2 RETURNING id
        """,
        (quiz_id, item_id, prompt, answer, list(wrong)),
        conn=conn,
    )
    return row is not None


async def remove_item(
    quiz_id: int,
    item_id: int,
    *,
    conn: asyncpg.Connection,
) -> bool:
    row = await pool.fetchone(
        "DELETE FROM community_quiz_questions WHERE quiz_id=$1 AND id=$2 RETURNING id",
        (quiz_id, item_id),
        conn=conn,
    )
    return row is not None


async def submit(guild_id: int, quiz_id: int, author_id: int, minimum: int) -> bool:
    row = await pool.fetchone(
        """
        UPDATE community_quizzes q SET status='waiting'
         WHERE q.guild_id=$1 AND q.id=$2 AND q.author_id=$3
           AND q.status IN ('draft', 'refused')
           AND (SELECT COUNT(*) FROM community_quiz_questions i
                 WHERE i.quiz_id = q.id) >= $4
        RETURNING q.id
        """,
        (guild_id, quiz_id, author_id, minimum),
    )
    return row is not None


async def decide(
    guild_id: int,
    quiz_id: int,
    revision: int,
    status: str,
    staff_id: int,
) -> bool:
    """Approve or refuse the revision staff read, if it still waits."""
    row = await pool.fetchone(
        """
        UPDATE community_quizzes SET status=$4, decided_by=$5
         WHERE guild_id=$1 AND id=$2 AND revision=$3 AND status='waiting'
        RETURNING id
        """,
        (guild_id, quiz_id, revision, status, staff_id),
    )
    return row is not None


async def delete(guild_id: int, quiz_id: int, author_id: int | None) -> bool:
    """Remove a quiz; with ``author_id`` only when that member wrote it."""
    row = await pool.fetchone(
        """
        DELETE FROM community_quizzes
         WHERE guild_id=$1 AND id=$2 AND ($3::bigint IS NULL OR author_id=$3)
        RETURNING id
        """,
        (guild_id, quiz_id, author_id),
    )
    return row is not None


async def delete_member(guild_id: int, user_id: int) -> int:
    """Everything of one member here: their quizzes, and their name on decisions."""
    removed = await pool.fetchall(
        "DELETE FROM community_quizzes WHERE guild_id=$1 AND author_id=$2 RETURNING id",
        (guild_id, user_id),
    )
    await pool.execute(
        "UPDATE community_quizzes SET decided_by=NULL "
        "WHERE guild_id=$1 AND decided_by=$2",
        (guild_id, user_id),
    )
    return len(removed)


async def delete_for_guild(guild_id: int) -> None:
    await pool.execute("DELETE FROM community_quizzes WHERE guild_id=$1", (guild_id,))

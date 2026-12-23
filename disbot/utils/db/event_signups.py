"""CRUD primitives for ``event_signups`` / ``event_signup_answers`` (migration 113).

See ``services/event_signup_service.py`` (the write boundary). Pure SQL — no
business logic.
"""

from __future__ import annotations

from typing import Any

from utils.db import pool

_COLUMNS = (
    "id, guild_id, channel_id, message_id, host_id, title, details, options, "
    "goal_total, goal_each, team_size, closes_at, status, created_at, closed_at"
)


async def create(
    *,
    guild_id: int,
    channel_id: int,
    host_id: int,
    title: str,
    details: str,
    options: list[dict[str, Any]],
    goal_total: int | None,
    goal_each: int | None,
    team_size: int | None,
    closes_at: Any,
) -> dict[str, Any]:
    """Insert an open sign-up (no message yet); return the new row."""
    row = await pool.fetchone(
        f"""
        INSERT INTO event_signups
            (guild_id, channel_id, host_id, title, details, options,
             goal_total, goal_each, team_size, closes_at)
        VALUES ($1, $2, $3, $4, $5, $6::jsonb, $7, $8, $9, $10)
        RETURNING {_COLUMNS}
        """,
        (
            guild_id,
            channel_id,
            host_id,
            title,
            details,
            options,
            goal_total,
            goal_each,
            team_size,
            closes_at,
        ),
    )
    if row is None:  # INSERT … RETURNING always yields a row
        raise RuntimeError("event sign-up insert returned no row")
    return row


async def set_message(signup_id: int, message_id: int) -> None:
    """Record the posted sign-up message."""
    await pool.execute(
        "UPDATE event_signups SET message_id=$2 WHERE id=$1",
        (signup_id, message_id),
    )


async def delete_unposted(signup_id: int) -> None:
    """Drop a sign-up whose message could not be posted."""
    await pool.execute(
        "DELETE FROM event_signups WHERE id=$1 AND message_id IS NULL",
        (signup_id,),
    )


async def get(signup_id: int) -> dict[str, Any] | None:
    """One sign-up by id."""
    return await pool.fetchone(
        f"SELECT {_COLUMNS} FROM event_signups WHERE id=$1",
        (signup_id,),
    )


async def get_by_message(message_id: int) -> dict[str, Any] | None:
    """The sign-up posted as ``message_id`` (the buttons' lookup)."""
    return await pool.fetchone(
        f"SELECT {_COLUMNS} FROM event_signups WHERE message_id=$1",
        (message_id,),
    )


async def open_for_guild(guild_id: int) -> list[dict[str, Any]]:
    """A guild's open sign-ups, newest first."""
    return await pool.fetchall(
        f"""
        SELECT {_COLUMNS} FROM event_signups
         WHERE guild_id=$1 AND status='open'
         ORDER BY id DESC
        """,
        (guild_id,),
    )


async def all_open() -> list[dict[str, Any]]:
    """Every open sign-up (the boot sweep reads all guilds)."""
    return await pool.fetchall(
        f"SELECT {_COLUMNS} FROM event_signups WHERE status='open' ORDER BY id",
    )


async def close(signup_id: int) -> dict[str, Any] | None:
    """Close an open sign-up, once; ``None`` when it was no longer open.

    The UPDATE takes the row lock that :func:`set_answer`'s ``FOR SHARE``
    waits on, so no answer lands after the final result was read.
    """
    return await pool.fetchone(
        f"""
        UPDATE event_signups SET status='closed', closed_at=NOW()
         WHERE id=$1 AND status='open'
        RETURNING {_COLUMNS}
        """,
        (signup_id,),
    )


async def set_answer(signup_id: int, user_id: int, option_index: int) -> bool:
    """Store (or replace) a member's answer; ``False`` when the sign-up is closed."""
    row = await pool.fetchone(
        """
        WITH s AS (
            SELECT id FROM event_signups
             WHERE id=$1 AND status='open'
               AND (closes_at IS NULL OR closes_at > NOW())
             FOR SHARE
        )
        INSERT INTO event_signup_answers (signup_id, user_id, option_index)
        SELECT id, $2, $3 FROM s
        ON CONFLICT (signup_id, user_id)
        DO UPDATE SET option_index=EXCLUDED.option_index, answered_at=NOW()
        RETURNING user_id
        """,
        (signup_id, user_id, option_index),
    )
    return row is not None


async def remove_answer(signup_id: int, user_id: int) -> bool:
    """Take back a member's answer while the sign-up is open."""
    row = await pool.fetchone(
        """
        WITH s AS (
            SELECT id FROM event_signups
             WHERE id=$1 AND status='open'
               AND (closes_at IS NULL OR closes_at > NOW())
             FOR SHARE
        )
        DELETE FROM event_signup_answers
         WHERE signup_id IN (SELECT id FROM s) AND user_id=$2
        RETURNING user_id
        """,
        (signup_id, user_id),
    )
    return row is not None


async def get_answer(signup_id: int, user_id: int) -> int | None:
    """A member's current answer (its position), if any."""
    row = await pool.fetchone(
        """
        SELECT option_index FROM event_signup_answers
         WHERE signup_id=$1 AND user_id=$2
        """,
        (signup_id, user_id),
    )
    return int(row["option_index"]) if row else None


async def answers(signup_id: int) -> list[dict[str, Any]]:
    """Every answer (``user_id``, ``option_index``), first answered first."""
    return await pool.fetchall(
        """
        SELECT user_id, option_index FROM event_signup_answers
         WHERE signup_id=$1 ORDER BY answered_at, user_id
        """,
        (signup_id,),
    )


async def delete_for_guild(guild_id: int) -> int:
    """Drop every sign-up (and, by cascade, its answers) for a departed guild."""
    rows = await pool.fetchall(
        "DELETE FROM event_signups WHERE guild_id=$1 RETURNING id",
        (guild_id,),
    )
    return len(rows)

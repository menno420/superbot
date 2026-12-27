"""Portraits members had drawn for their own card (migration 136).

Only :mod:`services.portrait_service` writes here.
"""

from __future__ import annotations

from typing import Any

from utils.db import pool


async def get(guild_id: int, user_id: int) -> dict[str, Any] | None:
    return await pool.fetchone(
        "SELECT image, reported_by FROM member_portraits "
        "WHERE guild_id=$1 AND user_id=$2",
        (guild_id, user_id),
    )


async def put(guild_id: int, user_id: int, image: bytes) -> bool:
    """Keep this one in place of the last; not while a reported one waits for staff."""
    row = await pool.fetchone(
        """INSERT INTO member_portraits (guild_id, user_id, image)
           VALUES ($1, $2, $3)
           ON CONFLICT (guild_id, user_id) DO UPDATE
              SET image = EXCLUDED.image, made_at = NOW()
            WHERE member_portraits.reported_by IS NULL
           RETURNING user_id""",
        (guild_id, user_id, image),
    )
    return row is not None


async def set_report(guild_id: int, user_id: int, reported_by: int | None) -> bool:
    """Report it once, or clear the report with ``None``; whether anything changed."""
    row = await pool.fetchone(
        "UPDATE member_portraits SET reported_by=$3::bigint "
        "WHERE guild_id=$1 AND user_id=$2 "
        "AND (reported_by IS NULL) <> ($3::bigint IS NULL) RETURNING user_id",
        (guild_id, user_id, reported_by),
    )
    return row is not None


async def delete(guild_id: int, user_id: int) -> bool:
    row = await pool.fetchone(
        "DELETE FROM member_portraits WHERE guild_id=$1 AND user_id=$2 "
        "RETURNING user_id",
        (guild_id, user_id),
    )
    return row is not None


async def delete_portraits_of_guild(guild_id: int) -> int:
    """Delete the portraits of a server the bot left. Returns the count."""
    rows = await pool.fetchall(
        "DELETE FROM member_portraits WHERE guild_id=$1 RETURNING user_id",
        (guild_id,),
    )
    return len(rows)

"""Reminders that still have to go out (migration 130).

Only :mod:`services.reminder_service` writes here.
"""

from __future__ import annotations

from datetime import datetime

from utils.db import pool


async def add(
    guild_id: int | None,
    channel_id: int,
    user_id: int,
    due_at: datetime,
    message: str,
    *,
    most: int,
) -> bool:
    """Keep one reminder; False when ``user_id`` has ``most`` waiting already."""
    row = await pool.fetchone(
        """INSERT INTO reminders (guild_id, channel_id, user_id, due_at, message)
           SELECT $1::bigint, $2::bigint, $3::bigint, $4::timestamptz, $5::text
            WHERE (SELECT count(*) FROM reminders WHERE user_id = $3) < $6
           RETURNING reminder_id""",
        (guild_id, channel_id, user_id, due_at, message, most),
    )
    return row is not None


async def take_due(now: datetime, *, most: int) -> list[dict]:
    """Remove and return what is due: taken once, so sent once."""
    return await pool.fetchall(
        """DELETE FROM reminders WHERE reminder_id IN (
               SELECT reminder_id FROM reminders WHERE due_at <= $1
                ORDER BY due_at LIMIT $2)
           RETURNING reminder_id, guild_id, channel_id, user_id, due_at, message""",
        (now, most),
    )


async def delete_for_guild(guild_id: int) -> int:
    """Delete the reminders of a server the bot left. Returns the count."""
    rows = await pool.fetchall(
        "DELETE FROM reminders WHERE guild_id=$1 RETURNING reminder_id",
        (guild_id,),
    )
    return len(rows)


__all__ = ["add", "delete_for_guild", "take_due"]

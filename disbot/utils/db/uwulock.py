"""CRUD primitives for ``uwulock_locks`` (migration 105).

Persists an uwulock's deadline plus its running recap counters so a
boot-time reconcile sweep can end or resume it after a restart — see
``services/uwulock_service.py`` (the write boundary). Pure SQL — no
business logic.
"""

from __future__ import annotations

from typing import Any

from utils.db import pool

_COLUMNS = (
    "guild_id, user_id, locked_by, channel_id, unlock_at, locked_at, "
    "message_count, top_line, top_score, style"
)


async def upsert_lock(
    *,
    guild_id: int,
    user_id: int,
    locked_by: int,
    channel_id: int,
    unlock_at: Any,
    style: str = "uwu",
) -> dict[str, Any] | None:
    """Create a lock, or replace an existing lock's deadline.

    A re-lock keeps ``locked_at`` and the message count, so the recap covers
    the whole time the member spent locked. The quoted top line is kept only
    when the re-lock is in the same channel (the recap is posted there); a
    re-lock elsewhere clears it so no line is quoted outside its channel.
    A re-lock also takes the new ``style`` (migration 107).
    """
    return await pool.fetchone(
        f"""
        INSERT INTO uwulock_locks
            (guild_id, user_id, locked_by, channel_id, unlock_at, style)
        VALUES ($1, $2, $3, $4, $5, $6)
        ON CONFLICT (guild_id, user_id) DO UPDATE
            SET locked_by = EXCLUDED.locked_by,
                style = EXCLUDED.style,
                channel_id = EXCLUDED.channel_id,
                unlock_at = EXCLUDED.unlock_at,
                top_line = CASE WHEN uwulock_locks.channel_id = EXCLUDED.channel_id
                                THEN uwulock_locks.top_line ELSE '' END,
                top_score = CASE WHEN uwulock_locks.channel_id = EXCLUDED.channel_id
                                 THEN uwulock_locks.top_score ELSE 0 END
        RETURNING {_COLUMNS}
        """,
        (guild_id, user_id, locked_by, channel_id, unlock_at, style),
    )


async def delete_lock(guild_id: int, user_id: int) -> dict[str, Any] | None:
    """Remove a lock; return the final row (for the recap) or ``None``."""
    return await pool.fetchone(
        f"DELETE FROM uwulock_locks WHERE guild_id=$1 AND user_id=$2 RETURNING {_COLUMNS}",
        (guild_id, user_id),
    )


async def record_message(
    guild_id: int,
    user_id: int,
    *,
    line: str,
    score: int,
) -> None:
    """Count one rewritten message; keep it as the top line if it scores higher."""
    await pool.execute(
        """
        UPDATE uwulock_locks
           SET message_count = message_count + 1,
               top_line = CASE WHEN $4 > top_score THEN $3 ELSE top_line END,
               top_score = GREATEST(top_score, $4)
         WHERE guild_id = $1 AND user_id = $2
        """,
        (guild_id, user_id, line, score),
    )


async def all_locks() -> list[dict[str, Any]]:
    """Every persisted lock (the boot reconcile sweep reads all guilds)."""
    return await pool.fetchall(f"SELECT {_COLUMNS} FROM uwulock_locks")


async def delete_all(guild_id: int) -> list[dict[str, Any]]:
    """End every lock in the guild; return the final rows (for the recaps)."""
    return await pool.fetchall(
        f"DELETE FROM uwulock_locks WHERE guild_id=$1 RETURNING {_COLUMNS}",
        (guild_id,),
    )


async def delete_for_guild(guild_id: int) -> int:
    """Drop every lock for a departed guild (teardown)."""
    return len(await delete_all(guild_id))

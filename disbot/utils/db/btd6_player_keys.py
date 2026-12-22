"""Remembered BTD6 keys (migration 112).

Personal data: never log a row, and never copy the key to another table.
Called only by :mod:`services.btd6_profile_service`.
"""

from __future__ import annotations

from utils.db import pool


async def get_key(user_id: int) -> str | None:
    """The member's remembered key, or ``None``."""
    row = await pool.get().fetchrow(
        "SELECT player_key FROM btd6_player_keys WHERE user_id = $1",
        user_id,
    )
    return row["player_key"] if row else None


async def upsert_key(user_id: int, player_key: str) -> None:
    """Remember ``player_key``, replacing an earlier one."""
    await pool.get().execute(
        """
        INSERT INTO btd6_player_keys (user_id, player_key)
        VALUES ($1, $2)
        ON CONFLICT (user_id) DO UPDATE SET
            player_key = EXCLUDED.player_key,
            saved_at = NOW()
        """,
        user_id,
        player_key,
    )


async def delete_key(user_id: int) -> None:
    """Delete the member's key. Fine when there is none."""
    await pool.get().execute(
        "DELETE FROM btd6_player_keys WHERE user_id = $1",
        user_id,
    )


__all__ = ["delete_key", "get_key", "upsert_key"]

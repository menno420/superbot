"""CRUD primitives for ``game_runs`` (migration 120).

The write boundary is ``services/game_run_service.py``. Pure SQL.
"""

from __future__ import annotations

from typing import Any

from utils.db import pool


async def keep_best(
    guild_id: int,
    game: str,
    user_id: int,
    level: int,
    amount: int,
) -> None:
    """Store a run when it is better than the one that is there."""
    await pool.execute(
        """
        INSERT INTO game_runs (guild_id, game, user_id, level, best)
        VALUES ($1, $2, $3, $4, $5)
        ON CONFLICT (guild_id, game, user_id, level) DO UPDATE
            SET best = GREATEST(game_runs.best, EXCLUDED.best)
        """,
        (guild_id, game, user_id, level, amount),
    )


async def best(
    guild_id: int,
    game: str,
    user_id: int | None = None,
) -> list[dict[str, Any]]:
    """The best runs, of one member or of everybody."""
    return await pool.fetchall(
        """
        SELECT user_id, level, best FROM game_runs
         WHERE guild_id=$1 AND game=$2 AND ($3::bigint IS NULL OR user_id=$3)
        """,
        (guild_id, game, user_id),
    )


async def delete_for_guild(guild_id: int) -> None:
    """Drop every record of a departed guild."""
    await pool.execute("DELETE FROM game_runs WHERE guild_id=$1", (guild_id,))


__all__ = ["best", "delete_for_guild", "keep_best"]

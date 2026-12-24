"""CRUD for the chosen character and the learned stats (migration 123).

Written only through ``services/character_service.py``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from utils.db import pool

if TYPE_CHECKING:
    import asyncpg


async def get_character(
    user_id: int,
    guild_id: int,
    *,
    conn: asyncpg.Connection | None = None,
) -> tuple[str | None, int]:
    """The chosen character, or ``None``, and how often this member chose."""
    row = await pool.fetchone(
        "SELECT character, changes FROM player_characters "
        "WHERE user_id=$1 AND guild_id=$2",
        (user_id, guild_id),
        conn=conn,
    )
    return (row["character"], int(row["changes"])) if row else (None, 0)


async def set_character(
    user_id: int,
    guild_id: int,
    character: str,
    *,
    changes: int,
    conn: asyncpg.Connection,
) -> bool:
    """Store the choice; ``False`` when another choice came in between."""
    row = await pool.fetchone(
        """INSERT INTO player_characters (user_id, guild_id, character, changes)
           VALUES ($1, $2, $3, 1)
           ON CONFLICT (user_id, guild_id) DO UPDATE SET
               character = $3,
               changes = player_characters.changes + 1,
               chosen_at = NOW()
           WHERE player_characters.changes = $4
           RETURNING changes""",
        (user_id, guild_id, character, changes),
        conn=conn,
    )
    return row is not None and int(row["changes"]) == changes + 1


async def get_stat_points(
    user_id: int,
    guild_id: int,
    *,
    conn: asyncpg.Connection | None = None,
) -> dict[str, int]:
    rows = await pool.fetchall(
        "SELECT stat, points FROM player_stats WHERE user_id=$1 AND guild_id=$2",
        (user_id, guild_id),
        conn=conn,
    )
    return {row["stat"]: int(row["points"]) for row in rows}


async def add_stat_points(
    user_id: int,
    guild_id: int,
    gained: Mapping[str, int],
    *,
    conn: asyncpg.Connection | None = None,
) -> None:
    # One statement, always in the same order: two at once can't lock each other.
    stats = sorted(gained)
    await pool.execute(
        """INSERT INTO player_stats (user_id, guild_id, stat, points)
           SELECT $1, $2, s, p FROM UNNEST($3::text[], $4::bigint[]) AS t (s, p)
           ON CONFLICT (user_id, guild_id, stat) DO UPDATE SET
               points = player_stats.points + EXCLUDED.points""",
        (user_id, guild_id, stats, [gained[s] for s in stats]),
        conn=conn,
    )


__all__ = ["add_stat_points", "get_character", "get_stat_points", "set_character"]

"""CRUD for the learned skills (migration 124).

Written only through ``services/skill_service.py``, and cleared by
``services/character_service.py`` when another character can't pay for them.
"""

from __future__ import annotations

from collections.abc import Collection
from typing import TYPE_CHECKING

from utils.db import pool

if TYPE_CHECKING:
    import asyncpg


async def lock_skills(
    user_id: int,
    guild_id: int,
    *,
    conn: asyncpg.Connection,
) -> None:
    """Until the end of this transaction only one change for this member."""
    await pool.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended($1, 124))",
        (f"skills:{guild_id}:{user_id}",),
        conn=conn,
    )


async def get_skills(
    user_id: int,
    guild_id: int,
    *,
    conn: asyncpg.Connection | None = None,
) -> dict[str, int]:
    """How often this member learned each skill; empty for who learned nothing."""
    rows = await pool.fetchall(
        "SELECT skill, rank FROM learned_skills WHERE user_id=$1 AND guild_id=$2",
        (user_id, guild_id),
        conn=conn,
    )
    return {row["skill"]: int(row["rank"]) for row in rows}


async def get_taken_moves(
    user_id: int,
    guild_id: int,
    *,
    conn: asyncpg.Connection | None = None,
) -> tuple[str, ...]:
    """The learned moves this member takes into a fight, oldest first."""
    rows = await pool.fetchall(
        "SELECT skill FROM learned_skills "
        "WHERE user_id=$1 AND guild_id=$2 AND taken ORDER BY learned_at, skill",
        (user_id, guild_id),
        conn=conn,
    )
    return tuple(row["skill"] for row in rows)


async def set_skill_rank(
    user_id: int,
    guild_id: int,
    skill: str,
    rank: int,
    *,
    taken: bool,
    conn: asyncpg.Connection,
) -> None:
    await pool.execute(
        """INSERT INTO learned_skills (user_id, guild_id, skill, rank, taken)
           VALUES ($1, $2, $3, $4, $5)
           ON CONFLICT (user_id, guild_id, skill) DO UPDATE SET rank = $4""",
        (user_id, guild_id, skill, rank, taken),
        conn=conn,
    )


async def set_taken_moves(
    user_id: int,
    guild_id: int,
    skills: Collection[str],
    *,
    conn: asyncpg.Connection,
) -> None:
    """Take exactly these along, and no others."""
    await pool.execute(
        "UPDATE learned_skills SET taken = (skill = ANY($3::text[])) "
        "WHERE user_id=$1 AND guild_id=$2",
        (user_id, guild_id, list(skills)),
        conn=conn,
    )


async def forget_skills(
    user_id: int,
    guild_id: int,
    skills: Collection[str],
    *,
    conn: asyncpg.Connection,
) -> None:
    """The points for these come back."""
    await pool.execute(
        "DELETE FROM learned_skills "
        "WHERE user_id=$1 AND guild_id=$2 AND skill = ANY($3::text[])",
        (user_id, guild_id, list(skills)),
        conn=conn,
    )


__all__ = [
    "forget_skills",
    "get_skills",
    "get_taken_moves",
    "lock_skills",
    "set_skill_rank",
    "set_taken_moves",
]

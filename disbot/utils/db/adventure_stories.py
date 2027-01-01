"""CRUD primitives for ``adventure_stories`` (migration 129): stories by an AI.

The write boundary is ``services/adventure/library.py``. Pure SQL, no rules.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from utils.db import pool

if TYPE_CHECKING:
    import asyncpg


async def get(
    story_id: int, *, conn: asyncpg.Connection | None = None
) -> dict[str, Any] | None:
    return await pool.fetchone(
        "SELECT id, guild_id, body FROM adventure_stories WHERE id=$1",
        (story_id,),
        conn=conn,
    )


async def of_guild(guild_id: int) -> list[dict[str, Any]]:
    return await pool.fetchall(
        "SELECT id, guild_id, body FROM adventure_stories WHERE guild_id=$1 ORDER BY id",
        (guild_id,),
    )


async def count(guild_id: int) -> int:
    row = await pool.fetchone(
        "SELECT COUNT(*) AS n FROM adventure_stories WHERE guild_id=$1",
        (guild_id,),
    )
    return int(row["n"]) if row else 0


async def insert(guild_id: int, body: dict[str, Any]) -> int:
    row = await pool.fetchone(
        "INSERT INTO adventure_stories (guild_id, body) VALUES ($1, $2) RETURNING id",
        (guild_id, body),
    )
    if row is None:  # INSERT … RETURNING always yields a row
        raise RuntimeError("adventure story insert returned no row")
    return int(row["id"])


async def count_try(guild_id: int, most: int) -> bool:
    """Count a story that is asked for today (UTC); ``False`` at the limit."""
    row = await pool.fetchone(
        """
        INSERT INTO adventure_ai_usage AS used (guild_id, day, stories)
        VALUES ($1, (NOW() AT TIME ZONE 'UTC')::date, 1)
        ON CONFLICT (guild_id, day) DO UPDATE SET stories=used.stories + 1
         WHERE used.stories < $2
        RETURNING stories
        """,
        (guild_id, most),
    )
    return row is not None


async def delete(
    guild_id: int,
    story_id: int,
    key: str,
    *,
    conn: asyncpg.Connection,
) -> bool:
    """Drop a story nobody is playing now, with its pictures."""
    row = await pool.fetchone(
        """
        DELETE FROM adventure_stories s
         WHERE s.id=$1 AND s.guild_id=$2
           AND NOT EXISTS (SELECT 1 FROM adventures a
                            WHERE a.story=$3
                              AND a.status IN ('lobby', 'active', 'paused'))
        RETURNING s.id
        """,
        (story_id, guild_id, key),
        conn=conn,
    )
    if row is None:
        return False
    await pool.execute(
        "DELETE FROM adventure_pictures WHERE split_part(story, ':', 1)=$1",
        (key,),
        conn=conn,
    )
    return True


async def delete_for_guild(guild_id: int) -> None:
    """Drop the stories of a departed guild, with their pictures."""
    await pool.execute(
        """
        DELETE FROM adventure_pictures WHERE split_part(story, ':', 1) IN
            (SELECT 'ai' || id FROM adventure_stories WHERE guild_id=$1)
        """,
        (guild_id,),
    )
    await pool.execute("DELETE FROM adventure_stories WHERE guild_id=$1", (guild_id,))

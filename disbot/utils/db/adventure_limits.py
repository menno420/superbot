"""CRUD for ``adventure_ai_limits`` (migration 145).

The write boundary is ``services/adventure/limits.py``.
"""

from __future__ import annotations

from typing import Any

from utils.db import pool


async def get(guild_id: int) -> dict[str, Any] | None:
    row = await pool.fetchone(
        """
        SELECT stories_a_day, stories_kept, texts_per_adventure, texts_a_day
          FROM adventure_ai_limits WHERE guild_id=$1
        """,
        (guild_id,),
    )
    return dict(row) if row else None


async def put(
    guild_id: int,
    *,
    stories_a_day: int,
    stories_kept: int,
    texts_per_adventure: int,
    texts_a_day: int,
    actor_id: int,
) -> None:
    await pool.execute(
        """
        INSERT INTO adventure_ai_limits (guild_id, stories_a_day, stories_kept,
                                         texts_per_adventure, texts_a_day, actor_id)
        VALUES ($1, $2, $3, $4, $5, $6)
        ON CONFLICT (guild_id) DO UPDATE
           SET stories_a_day=EXCLUDED.stories_a_day,
               stories_kept=EXCLUDED.stories_kept,
               texts_per_adventure=EXCLUDED.texts_per_adventure,
               texts_a_day=EXCLUDED.texts_a_day,
               actor_id=EXCLUDED.actor_id, updated_at=NOW()
        """,
        (
            guild_id,
            stories_a_day,
            stories_kept,
            texts_per_adventure,
            texts_a_day,
            actor_id,
        ),
    )


async def delete_for_guild(guild_id: int) -> None:
    await pool.execute("DELETE FROM adventure_ai_limits WHERE guild_id=$1", (guild_id,))


__all__ = ["delete_for_guild", "get", "put"]

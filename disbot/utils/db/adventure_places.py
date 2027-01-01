"""CRUD for ``adventure_channel_modes`` (migration 145).

The write boundary is ``services/adventure/places.py``.
"""

from __future__ import annotations

from typing import Any

from utils.db import pool


async def of_guild(guild_id: int) -> list[dict[str, Any]]:
    return await pool.fetchall(
        "SELECT channel_id, name, value FROM adventure_channel_modes WHERE guild_id=$1",
        (guild_id,),
    )


async def set_channel_mode(
    guild_id: int, channel_id: int, name: str, value: str, actor_id: int
) -> None:
    await pool.execute(
        """
        INSERT INTO adventure_channel_modes (guild_id, channel_id, name, value, actor_id)
        VALUES ($1, $2, $3, $4, $5)
        ON CONFLICT (guild_id, channel_id, name) DO UPDATE
           SET value=EXCLUDED.value, actor_id=EXCLUDED.actor_id, updated_at=NOW()
        """,
        (guild_id, channel_id, name, value, actor_id),
    )


async def clear_channel_mode(guild_id: int, channel_id: int, name: str) -> None:
    await pool.execute(
        "DELETE FROM adventure_channel_modes "
        "WHERE guild_id=$1 AND channel_id=$2 AND name=$3",
        (guild_id, channel_id, name),
    )


async def delete_channel(guild_id: int, channel_id: int) -> None:
    await pool.execute(
        "DELETE FROM adventure_channel_modes WHERE guild_id=$1 AND channel_id=$2",
        (guild_id, channel_id),
    )


async def delete_for_guild(guild_id: int) -> None:
    await pool.execute(
        "DELETE FROM adventure_channel_modes WHERE guild_id=$1", (guild_id,)
    )


__all__ = [
    "clear_channel_mode",
    "delete_channel",
    "delete_for_guild",
    "of_guild",
    "set_channel_mode",
]

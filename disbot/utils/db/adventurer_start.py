"""CRUD for the start for new members (migration 134).

Written only through ``services/adventurer_start.py``.
"""

from __future__ import annotations

from typing import Any

from utils.db import pool

_SAVE = {
    "start_channel_id": "INSERT INTO adventurer_start (guild_id, start_channel_id) "
    "VALUES ($1, $2) ON CONFLICT (guild_id) DO UPDATE SET start_channel_id = $2",
    "role_id": "INSERT INTO adventurer_start (guild_id, role_id) "
    "VALUES ($1, $2) ON CONFLICT (guild_id) DO UPDATE SET role_id = $2",
    "visible_ids": "INSERT INTO adventurer_start (guild_id, visible_ids) "
    "VALUES ($1, $2) ON CONFLICT (guild_id) DO UPDATE SET visible_ids = $2",
    "open_ids": "INSERT INTO adventurer_start (guild_id, open_ids) "
    "VALUES ($1, $2) ON CONFLICT (guild_id) DO UPDATE SET open_ids = $2",
}


async def get(guild_id: int) -> dict[str, Any] | None:
    return await pool.fetchone(
        "SELECT * FROM adventurer_start WHERE guild_id=$1",
        (guild_id,),
    )


async def save_choice(guild_id: int, name: str, value: int | list[int] | None) -> None:
    """Store one thing staff chose; it changes nothing on the server itself."""
    await pool.execute(_SAVE[name], (guild_id, value))


async def set_on(
    guild_id: int,
    is_on: bool,
    message: tuple[int, int] | None,
) -> None:
    """Switch the start on or off; *message* is its channel id and message id."""
    channel_id, message_id = message or (None, None)
    await pool.execute(
        "UPDATE adventurer_start SET is_on=$2, message_channel_id=$3, message_id=$4 "
        "WHERE guild_id=$1",
        (guild_id, is_on, channel_id, message_id),
    )


async def saved_channels(guild_id: int) -> list[dict[str, Any]]:
    return await pool.fetchall(
        "SELECT channel_id, overwrites, written, done FROM adventurer_start_channels "
        "WHERE guild_id=$1 ORDER BY saved_at, channel_id",
        (guild_id,),
    )


async def save_channel(
    guild_id: int,
    channel_id: int,
    overwrites: list[dict[str, Any]],
    written: dict[str, bool],
) -> None:
    """Keep a channel's permissions before they change.

    The first copy stays: a second change must not make our own the earlier ones.
    """
    await pool.execute(
        """INSERT INTO adventurer_start_channels
               (guild_id, channel_id, overwrites, written)
           VALUES ($1, $2, $3::jsonb, $4::jsonb)
           ON CONFLICT (guild_id, channel_id) DO UPDATE SET
               written = adventurer_start_channels.written || EXCLUDED.written,
               done = FALSE""",
        (guild_id, channel_id, overwrites, written),
    )


async def set_done(guild_id: int, channel_id: int, done: bool) -> None:
    await pool.execute(
        "UPDATE adventurer_start_channels SET done=$3 "
        "WHERE guild_id=$1 AND channel_id=$2",
        (guild_id, channel_id, done),
    )


async def forget_channel(guild_id: int, channel_id: int) -> None:
    await pool.execute(
        "DELETE FROM adventurer_start_channels WHERE guild_id=$1 AND channel_id=$2",
        (guild_id, channel_id),
    )


async def add_adventurer(guild_id: int, user_id: int) -> bool:
    """Remember that this member chose; ``False`` when that was known already."""
    row = await pool.fetchone(
        "INSERT INTO adventurers (guild_id, user_id) VALUES ($1, $2) "
        "ON CONFLICT DO NOTHING RETURNING user_id",
        (guild_id, user_id),
    )
    return row is not None


async def is_adventurer(guild_id: int, user_id: int) -> bool:
    row = await pool.fetchone(
        "SELECT 1 AS yes FROM adventurers WHERE guild_id=$1 AND user_id=$2",
        (guild_id, user_id),
    )
    return row is not None


async def delete_for_guild(guild_id: int) -> int:
    """Drop everything about a departed guild (teardown)."""
    rows = await pool.fetchall(
        """WITH settings AS (DELETE FROM adventurer_start WHERE guild_id=$1),
                channels AS (DELETE FROM adventurer_start_channels WHERE guild_id=$1)
           DELETE FROM adventurers WHERE guild_id=$1 RETURNING user_id""",
        (guild_id,),
    )
    return len(rows)

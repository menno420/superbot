"""CRUD primitives for ``proof_channel_snapshots`` (migration 109).

One row per open prize session: the proof channel's permissions from before
the session, so ending it puts exactly those back. The write boundary is
``services/proof_session.py``. Pure SQL — no business logic.
"""

from __future__ import annotations

from typing import Any

from utils.db import pool


async def insert_if_absent(
    *,
    guild_id: int,
    channel_id: int,
    synced: bool,
    category_id: int | None,
    overwrites: list[dict[str, Any]],
) -> bool:
    """Save a session's starting permissions; ``False`` if one is already saved.

    Never replaces an existing row: during a session the channel holds the
    winner-only permissions, which are not the ones to restore.
    """
    row = await pool.fetchone(
        """
        INSERT INTO proof_channel_snapshots
            (guild_id, channel_id, synced, category_id, overwrites)
        VALUES ($1, $2, $3, $4, $5::jsonb)
        ON CONFLICT (guild_id, channel_id) DO NOTHING
        RETURNING channel_id
        """,
        (guild_id, channel_id, synced, category_id, overwrites),
    )
    return row is not None


async def get(guild_id: int, channel_id: int) -> dict[str, Any] | None:
    """The saved permissions for a channel's open session, or ``None``."""
    return await pool.fetchone(
        "SELECT synced, category_id, overwrites FROM proof_channel_snapshots "
        "WHERE guild_id=$1 AND channel_id=$2",
        (guild_id, channel_id),
    )


async def channel_ids_for_guild(guild_id: int) -> list[int]:
    """Every channel in the guild with an open session."""
    rows = await pool.fetchall(
        "SELECT channel_id FROM proof_channel_snapshots WHERE guild_id=$1 "
        "ORDER BY created_at",
        (guild_id,),
    )
    return [int(row["channel_id"]) for row in rows]


async def delete(guild_id: int, channel_id: int) -> None:
    """Drop a channel's saved permissions only (its grant never happened)."""
    await pool.execute(
        "DELETE FROM proof_channel_snapshots WHERE guild_id=$1 AND channel_id=$2",
        (guild_id, channel_id),
    )


async def delete_session(guild_id: int, channel_id: int) -> None:
    """Drop everything stored about an ended session, in one statement.

    The saved permissions and the timed deadline go together: a deadline left
    without its saved permissions would read as a session from before
    snapshots existed.
    """
    await pool.execute(
        """
        WITH deadline AS (
            DELETE FROM proof_channel_locks WHERE guild_id=$1 AND channel_id=$2
        )
        DELETE FROM proof_channel_snapshots WHERE guild_id=$1 AND channel_id=$2
        """,
        (guild_id, channel_id),
    )


async def delete_for_guild(guild_id: int) -> int:
    """Drop every saved row for a departed guild (teardown)."""
    rows = await pool.fetchall(
        "DELETE FROM proof_channel_snapshots WHERE guild_id=$1 RETURNING channel_id",
        (guild_id,),
    )
    return len(rows)

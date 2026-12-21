"""CRUD primitives for ``giveaways`` / ``giveaway_entries`` (migration 108).

See ``services/giveaway_service.py`` (the write boundary). Pure SQL — no
business logic.
"""

from __future__ import annotations

from typing import Any

import asyncpg

from utils.db import pool

_COLUMNS = (
    "id, guild_id, channel_id, message_id, host_id, prize, winners_count, "
    "required_role_id, ends_at, status, winner_ids, created_at, ended_at"
)


async def create(
    *,
    guild_id: int,
    channel_id: int,
    host_id: int,
    prize: str,
    winners_count: int,
    required_role_id: int | None,
    ends_at: Any,
) -> dict[str, Any]:
    """Insert a running giveaway (no message yet); return the new row."""
    row = await pool.fetchone(
        f"""
        INSERT INTO giveaways
            (guild_id, channel_id, host_id, prize, winners_count,
             required_role_id, ends_at)
        VALUES ($1, $2, $3, $4, $5, $6, $7)
        RETURNING {_COLUMNS}
        """,
        (
            guild_id,
            channel_id,
            host_id,
            prize,
            winners_count,
            required_role_id,
            ends_at,
        ),
    )
    if row is None:  # INSERT … RETURNING always yields a row
        raise RuntimeError("giveaway insert returned no row")
    return row


async def set_message(giveaway_id: int, message_id: int) -> None:
    """Record the posted giveaway message."""
    await pool.execute(
        "UPDATE giveaways SET message_id=$2 WHERE id=$1",
        (giveaway_id, message_id),
    )


async def delete_unposted(giveaway_id: int) -> None:
    """Drop a giveaway whose message could not be posted."""
    await pool.execute("DELETE FROM giveaways WHERE id=$1", (giveaway_id,))


async def get(giveaway_id: int) -> dict[str, Any] | None:
    """One giveaway by id."""
    return await pool.fetchone(
        f"SELECT {_COLUMNS} FROM giveaways WHERE id=$1",
        (giveaway_id,),
    )


async def get_by_message(message_id: int) -> dict[str, Any] | None:
    """The giveaway posted as ``message_id`` (the Enter button's lookup)."""
    return await pool.fetchone(
        f"SELECT {_COLUMNS} FROM giveaways WHERE message_id=$1",
        (message_id,),
    )


async def running_for_guild(guild_id: int) -> list[dict[str, Any]]:
    """A guild's running giveaways, soonest ending first."""
    return await pool.fetchall(
        f"""
        SELECT {_COLUMNS} FROM giveaways
         WHERE guild_id=$1 AND status='running'
         ORDER BY ends_at, id
        """,
        (guild_id,),
    )


async def all_running() -> list[dict[str, Any]]:
    """Every running giveaway (the boot sweep reads all guilds)."""
    return await pool.fetchall(
        f"SELECT {_COLUMNS} FROM giveaways WHERE status='running' ORDER BY ends_at",
    )


async def finish(
    giveaway_id: int,
    status: str,
    *,
    conn: asyncpg.Connection | None = None,
) -> dict[str, Any] | None:
    """Move a running giveaway to ``status`` (ended / cancelled), once.

    Returns the updated row, or ``None`` when it was no longer running — the
    race guard between the end timer and a staff end/cancel. The UPDATE takes
    the row lock that :func:`add_entry`'s ``FOR SHARE`` waits on.
    """
    return await pool.fetchone(
        f"""
        UPDATE giveaways SET status=$2, ended_at=NOW()
         WHERE id=$1 AND status='running'
        RETURNING {_COLUMNS}
        """,
        (giveaway_id, status),
        conn=conn,
    )


async def add_winners(
    giveaway_id: int,
    winner_ids: list[int],
    *,
    conn: asyncpg.Connection | None = None,
) -> None:
    """Append drawn members to the giveaway's winners."""
    await pool.execute(
        "UPDATE giveaways SET winner_ids = winner_ids || $2::bigint[] WHERE id=$1",
        (giveaway_id, winner_ids),
        conn=conn,
    )


async def add_entry(giveaway_id: int, user_id: int) -> tuple[bool, bool]:
    """Enter a member while the giveaway is open; return ``(open, inserted)``.

    Open means running and before its end time. ``FOR SHARE`` on the
    giveaway row serialises an entry with the draw: an entry either commits
    before the draw reads the entries, or waits and finds it closed — never
    "You're in!" for an entry the draw did not see.
    """
    row = await pool.fetchone(
        """
        WITH g AS (
            SELECT id FROM giveaways
             WHERE id=$1 AND status='running' AND ends_at > NOW()
             FOR SHARE
        ), ins AS (
            INSERT INTO giveaway_entries (giveaway_id, user_id)
            SELECT id, $2 FROM g
            ON CONFLICT DO NOTHING
            RETURNING user_id
        )
        SELECT EXISTS (SELECT 1 FROM g) AS open,
               EXISTS (SELECT 1 FROM ins) AS inserted
        """,
        (giveaway_id, user_id),
    )
    if row is None:
        return False, False
    return bool(row["open"]), bool(row["inserted"])


async def remove_entry(giveaway_id: int, user_id: int) -> bool:
    """Withdraw a member's entry while the giveaway runs; ``False`` otherwise."""
    row = await pool.fetchone(
        """
        DELETE FROM giveaway_entries
         WHERE giveaway_id=$1 AND user_id=$2
           AND EXISTS (
               SELECT 1 FROM giveaways
                WHERE id=$1 AND status='running'
                FOR SHARE
           )
        RETURNING user_id
        """,
        (giveaway_id, user_id),
    )
    return row is not None


async def entry_ids(
    giveaway_id: int,
    *,
    conn: asyncpg.Connection | None = None,
) -> list[int]:
    """Every entered member id, in entry order."""
    rows = await pool.fetchall(
        "SELECT user_id FROM giveaway_entries WHERE giveaway_id=$1 ORDER BY entered_at, user_id",
        (giveaway_id,),
        conn=conn,
    )
    return [int(r["user_id"]) for r in rows]


async def entry_count(giveaway_id: int) -> int:
    """How many members entered."""
    row = await pool.fetchone(
        "SELECT COUNT(*) AS n FROM giveaway_entries WHERE giveaway_id=$1",
        (giveaway_id,),
    )
    return int(row["n"]) if row else 0


async def delete_for_guild(guild_id: int) -> int:
    """Drop every giveaway (and, by cascade, its entries) for a departed guild."""
    rows = await pool.fetchall(
        "DELETE FROM giveaways WHERE guild_id=$1 RETURNING id",
        (guild_id,),
    )
    return len(rows)

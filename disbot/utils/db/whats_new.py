"""Which news about SuperBot a server has had (migration 135).

Only :mod:`services.whats_new_service` writes here.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from utils.db import pool


async def begin(guild_id: int, keys: Sequence[str]) -> None:
    """Count all news up to now as had, so a new channel starts empty."""
    await pool.execute(
        "INSERT INTO whats_new_seen (guild_id, entry_key) "
        "SELECT $1::bigint, unnest($2::text[]) ON CONFLICT DO NOTHING",
        (guild_id, list(keys)),
    )


async def claim(
    guild_id: int,
    *,
    post: Sequence[str],
    skip: Sequence[str],
    today: date,
) -> list[str]:
    """The keys of *post* this caller must send now; never the same twice.

    Empty when the server had its post for *today*, or when this is the first
    time here: then everything counts as had. *skip* is marked as had.
    """
    async with pool.transaction() as conn:
        await pool.execute(
            "SELECT pg_advisory_xact_lock(135, hashtext($1::text))",
            (str(guild_id),),
            conn=conn,
        )
        row = await pool.fetchone(
            "SELECT COUNT(*) AS known, COUNT(*) FILTER (WHERE posted_on = $2) AS now "
            "FROM whats_new_seen WHERE guild_id = $1",
            (guild_id, today),
            conn=conn,
        )
        known = bool(row and row["known"])
        if known and row and row["now"]:
            return []
        await pool.execute(
            "INSERT INTO whats_new_seen (guild_id, entry_key) "
            "SELECT $1::bigint, unnest($2::text[]) ON CONFLICT DO NOTHING",
            (guild_id, [*skip, *([] if known else post)]),
            conn=conn,
        )
        if not known:
            return []
        rows = await pool.fetchall(
            "INSERT INTO whats_new_seen (guild_id, entry_key, posted_on) "
            "SELECT $1::bigint, unnest($2::text[]), $3::date "
            "ON CONFLICT DO NOTHING RETURNING entry_key",
            (guild_id, list(post), today),
            conn=conn,
        )
    return [str(found["entry_key"]) for found in rows]


__all__ = ["begin", "claim"]

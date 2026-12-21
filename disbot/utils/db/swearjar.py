"""CRUD primitives for ``swear_jar`` (migration 106).

One row per (guild, member): the running swear count and the coins paid into
the jar. See ``services/swearjar_service.py`` (the write boundary). Pure SQL —
no business logic.
"""

from __future__ import annotations

from typing import Any

import asyncpg

from utils.db import pool


async def add(
    guild_id: int,
    user_id: int,
    *,
    swears: int,
    coins: int,
    conn: asyncpg.Connection | None = None,
) -> dict[str, Any] | None:
    """Add to a member's tally (creating the row); return the new totals.

    ``conn`` joins a caller-owned transaction (the fine's debit, so the coins
    and the tally commit together).
    """
    return await pool.fetchone(
        """
        INSERT INTO swear_jar (guild_id, user_id, swears, coins)
        VALUES ($1, $2, $3, $4)
        ON CONFLICT (guild_id, user_id) DO UPDATE
            SET swears = swear_jar.swears + EXCLUDED.swears,
                coins = swear_jar.coins + EXCLUDED.coins,
                last_at = NOW()
        RETURNING guild_id, user_id, swears, coins
        """,
        (guild_id, user_id, swears, coins),
        conn=conn,
    )


async def get_member(guild_id: int, user_id: int) -> dict[str, Any] | None:
    """One member's tally, or ``None`` when they have never sworn."""
    return await pool.fetchone(
        "SELECT user_id, swears, coins FROM swear_jar WHERE guild_id=$1 AND user_id=$2",
        (guild_id, user_id),
    )


async def top(guild_id: int, limit: int) -> list[dict[str, Any]]:
    """The guild's biggest swearers, highest count first."""
    return await pool.fetchall(
        """
        SELECT user_id, swears, coins FROM swear_jar
         WHERE guild_id = $1 AND swears > 0
         ORDER BY swears DESC, user_id
         LIMIT $2
        """,
        (guild_id, limit),
    )


async def totals(guild_id: int) -> dict[str, Any]:
    """The guild's jar: total swears, total coins, how many members."""
    row = await pool.fetchone(
        """
        SELECT COALESCE(SUM(swears), 0)::BIGINT AS swears,
               COALESCE(SUM(coins), 0)::BIGINT AS coins,
               COUNT(*) FILTER (WHERE swears > 0)::BIGINT AS members
          FROM swear_jar WHERE guild_id = $1
        """,
        (guild_id,),
    )
    return row or {"swears": 0, "coins": 0, "members": 0}


async def delete_member(guild_id: int, user_id: int) -> dict[str, Any] | None:
    """Empty one member's tally; return the row it had (``None`` if none)."""
    return await pool.fetchone(
        "DELETE FROM swear_jar WHERE guild_id=$1 AND user_id=$2 "
        "RETURNING user_id, swears, coins",
        (guild_id, user_id),
    )


async def clear_guild(guild_id: int) -> int:
    """Empty the whole jar for a guild (the staff reset)."""
    rows = await pool.fetchall(
        "DELETE FROM swear_jar WHERE guild_id=$1 RETURNING user_id",
        (guild_id,),
    )
    return len(rows)


async def delete_for_guild(guild_id: int) -> int:
    """Drop every tally for a departed guild (teardown)."""
    return await clear_guild(guild_id)

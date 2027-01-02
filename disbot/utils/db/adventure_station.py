"""Adventure workshop persistence. All station writes use a locked current row."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any

from utils.db import pool

if TYPE_CHECKING:
    import asyncpg


async def roster(
    guild: int, user: int, *, conn: asyncpg.Connection | None = None
) -> dict[str, Any] | None:
    return await pool.fetchone(
        "SELECT * FROM adventure_rosters WHERE guild_id=$1 AND user_id=$2",
        (guild, user),
        conn=conn,
    )


async def store(
    guild: int, user: int, version: int, raw: str, selected: int | None
) -> bool:
    args = (guild, user, raw, selected)
    if version == 0:
        return bool(
            await pool.fetchone(
                "INSERT INTO adventure_rosters(guild_id,user_id,workshop,selected,version) "
                "VALUES ($1,$2,$3,$4,1) ON CONFLICT DO NOTHING RETURNING version",
                args,
            )
        )
    return bool(
        await pool.fetchone(
            "UPDATE adventure_rosters SET workshop=$3,selected=$4,version=version+1 "
            "WHERE guild_id=$1 AND user_id=$2 AND version=$5 RETURNING version",
            (*args, version),
        )
    )


async def table(
    guild: int, channel: int, *, conn: asyncpg.Connection | None = None
) -> dict[str, Any] | None:
    query = "SELECT * FROM adventure_stations WHERE guild_id=$1 AND channel_id=$2 AND expires>now()"
    return await pool.fetchone(
        query + " FOR UPDATE" if conn else query, (guild, channel), conn=conn
    )


async def invite(
    guild: int,
    channel: int,
    user: int,
    character: int,
    revision: int,
    ttl: timedelta,
    *,
    conn: asyncpg.Connection,
) -> None:
    await pool.execute(
        "DELETE FROM adventure_stations WHERE guild_id=$1 AND (expires<=now() OR (channel_id=$2 AND status='done'))",
        (guild, channel),
        conn=conn,
    )
    await pool.execute(
        "INSERT INTO adventure_stations (guild_id,channel_id,host,character_id,revision,status,expires) "
        "VALUES ($1,$2,$3,$4,$5,'lobby',now()+$6::interval)",
        (guild, channel, user, character, revision, ttl),
        conn=conn,
    )


async def update(
    row: dict[str, Any], ttl: timedelta, *, conn: asyncpg.Connection
) -> None:
    await pool.execute(
        "UPDATE adventure_stations SET status=$2,guest=$3,receipt=$4,generation=$5,attempts=$6,expires=now()+$7::interval WHERE id=$1",
        (
            row["id"],
            row["status"],
            row["guest"],
            row["receipt"],
            row["generation"],
            row["attempts"],
            ttl,
        ),
        conn=conn,
    )


async def count(
    guild: int, user: int | None = None, *, conn: asyncpg.Connection
) -> int:
    row = await pool.fetchone(
        "SELECT COUNT(*) AS n FROM adventure_stations WHERE guild_id=$1 AND expires>now() AND status<>'done' "
        "AND ($2::bigint IS NULL OR $2 IN (host,guest))",
        (guild, user),
        conn=conn,
    )
    return int(row["n"]) if row else 0


async def clear(guild: int, user: int | None = None) -> None:
    await pool.execute(
        "DELETE FROM adventure_rosters WHERE guild_id=$1 AND ($2::bigint IS NULL OR user_id=$2)",
        (guild, user),
    )

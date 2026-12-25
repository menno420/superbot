"""Backgrounds a server had made by the AI (migration 131).

Only :mod:`services.server_background_service` writes here.
"""

from __future__ import annotations

from typing import Any

from utils.db import pool


async def of_guild(guild_id: int) -> list[dict[str, Any]]:
    """Number and name of each, oldest first; not the pictures."""
    return await pool.fetchall(
        "SELECT background_id, name FROM server_backgrounds "
        "WHERE guild_id=$1 ORDER BY background_id",
        (guild_id,),
    )


async def get(guild_id: int, background_id: int) -> dict[str, Any] | None:
    return await pool.fetchone(
        "SELECT name, image FROM server_backgrounds "
        "WHERE guild_id=$1 AND background_id=$2",
        (guild_id, background_id),
    )


async def add(
    *,
    guild_id: int,
    name: str,
    image: bytes,
    made_by: int,
    most: int,
) -> int | None:
    """Keep one; ``None`` when the server has ``most`` already.

    The lock is one for each server, so two people at once cannot pass the limit.
    """
    async with pool.transaction() as conn:
        await pool.execute(
            "SELECT pg_advisory_xact_lock(131, hashtext($1::text))",
            (str(guild_id),),
            conn=conn,
        )
        row = await pool.fetchone(
            """INSERT INTO server_backgrounds (guild_id, name, image, made_by)
               SELECT $1::bigint, $2::text, $3::bytea, $4::bigint
                WHERE (SELECT count(*) FROM server_backgrounds WHERE guild_id=$1) < $5
               RETURNING background_id""",
            (guild_id, name, image, made_by, most),
            conn=conn,
        )
    return int(row["background_id"]) if row is not None else None


async def delete(guild_id: int, background_id: int) -> bool:
    row = await pool.fetchone(
        "DELETE FROM server_backgrounds WHERE guild_id=$1 AND background_id=$2 "
        "RETURNING background_id",
        (guild_id, background_id),
    )
    return row is not None


async def delete_backgrounds_of_guild(guild_id: int) -> int:
    """Delete the backgrounds of a server the bot left. Returns the count."""
    rows = await pool.fetchall(
        "DELETE FROM server_backgrounds WHERE guild_id=$1 RETURNING background_id",
        (guild_id,),
    )
    return len(rows)

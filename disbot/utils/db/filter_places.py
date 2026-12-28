"""CRUD for ``filter_place_values`` (migration 138): a filter's own values in one place."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from utils.db import change_history, pool


async def list_for_guild(guild_id: int) -> list[dict[str, Any]]:
    """Every own value of the channels and categories of a server."""
    rows = await pool.get().fetch(
        "SELECT scope_type, scope_id, name, value FROM filter_place_values "
        "WHERE guild_id = $1 ORDER BY scope_type, scope_id, name",
        guild_id,
    )
    return [dict(row) for row in rows]


async def write(
    *,
    guild_id: int,
    scope_type: str,
    scope_id: int,
    values: Mapping[str, str | None],
    actor_id: int | None,
) -> None:
    """Save these values for one place, all or nothing; ``None`` removes one."""
    gone = [name for name, value in values.items() if value is None]
    async with change_history.history_transaction(guild_id, "values") as conn:
        await conn.execute(
            """
            DELETE FROM filter_place_values
             WHERE guild_id = $1 AND scope_type = $2 AND scope_id = $3
               AND name = ANY($4::text[])
            """,
            guild_id,
            scope_type,
            scope_id,
            gone,
        )
        await conn.executemany(
            """
            INSERT INTO filter_place_values
                (guild_id, scope_type, scope_id, name, value, actor_id)
            VALUES ($1, $2, $3, $4, $5, $6)
            ON CONFLICT (guild_id, scope_type, scope_id, name)
            DO UPDATE SET value = EXCLUDED.value,
                          actor_id = EXCLUDED.actor_id,
                          updated_at = NOW()
            """,
            [
                (guild_id, scope_type, scope_id, name, value, actor_id)
                for name, value in values.items()
                if value is not None
            ],
        )


async def list_places() -> list[dict[str, Any]]:
    """Every channel and category with a value of its own, in all servers."""
    rows = await pool.get().fetch(
        "SELECT DISTINCT guild_id, scope_id FROM filter_place_values"
    )
    return [dict(row) for row in rows]


async def delete_places(guild_id: int, scope_ids: list[int]) -> int:
    """Drop every value of these channels and categories. How many there were."""
    rows = await pool.get().fetch(
        "DELETE FROM filter_place_values "
        "WHERE guild_id = $1 AND scope_id = ANY($2::bigint[]) RETURNING name",
        guild_id,
        scope_ids,
    )
    return len(rows)


__all__ = ["delete_places", "list_for_guild", "list_places", "write"]

"""CRUD for ``word_lists`` (migration 141): named lists of blocked words."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import asyncpg

from utils.db import change_history, pool

FIELDS = ("name", "words", "enabled", "action", "member_text")
_COLUMNS = f"id, {', '.join(FIELDS)}"


class NameTakenError(Exception):
    """This server has a list with that name already."""


async def list_for_guild(guild_id: int) -> list[dict[str, Any]]:
    """Every list of a server, the oldest first."""
    rows = await pool.get().fetch(
        f"SELECT {_COLUMNS} FROM word_lists WHERE guild_id = $1 ORDER BY id",  # noqa: S608
        guild_id,
    )
    return [dict(row) for row in rows]


async def add(
    guild_id: int, values: dict[str, Any], *, list_id: int | None = None
) -> int:
    """Save a new list, or a deleted one under its old *list_id*. Its id."""
    names, given = list(FIELDS), [values[name] for name in FIELDS]
    if list_id is not None:
        names, given = ["id", *names], [list_id, *given]
    places = ", ".join(f"${n}" for n in range(2, len(given) + 2))
    try:
        async with change_history.history_transaction(guild_id, "word_list") as conn:
            return int(
                await conn.fetchval(
                    f"INSERT INTO word_lists (guild_id, {', '.join(names)}) "  # noqa: S608
                    f"VALUES ($1, {places}) RETURNING id",
                    guild_id,
                    *given,
                )
            )
    except asyncpg.UniqueViolationError as exc:
        raise NameTakenError from exc


async def change(
    guild_id: int,
    list_id: int,
    edit: Callable[[dict[str, Any]], dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Change one list; ``edit`` gets it as it is and returns what is different.

    The row is locked meanwhile, so two people who add words at once both keep theirs.
    Returns what changed, before and after; ``None`` when there is no such list.
    """
    async with change_history.history_transaction(guild_id, "word_list") as conn:
        row = await conn.fetchrow(
            f"SELECT {_COLUMNS} FROM word_lists "  # noqa: S608
            "WHERE guild_id = $1 AND id = $2 FOR UPDATE",
            guild_id,
            list_id,
        )
        if row is None:
            return None
        now = dict(row)
        after = {k: v for k, v in edit(now).items() if v != now[k]}
        if after:
            new = {**now, **after}
            try:
                await conn.execute(
                    """
                    UPDATE word_lists
                       SET name = $3, words = $4, enabled = $5, action = $6,
                           member_text = $7, updated_at = NOW()
                     WHERE guild_id = $1 AND id = $2
                    """,
                    guild_id,
                    list_id,
                    *(new[name] for name in FIELDS),
                )
            except asyncpg.UniqueViolationError as exc:
                raise NameTakenError from exc
        return {name: now[name] for name in after}, after


async def delete(guild_id: int, list_id: int) -> dict[str, Any] | None:
    """Delete one list. What it was, or ``None``."""
    async with change_history.history_transaction(guild_id, "word_list") as conn:
        row = await conn.fetchrow(
            f"DELETE FROM word_lists WHERE guild_id = $1 AND id = $2 RETURNING {_COLUMNS}",  # noqa: S608
            guild_id,
            list_id,
        )
    return dict(row) if row else None


async def locked(
    conn: asyncpg.Connection, guild_id: int, list_id: int
) -> dict[str, Any] | None:
    """One list as the history keeps it, locked until the transaction of *conn* ends."""
    row = await conn.fetchrow(
        f"SELECT {', '.join(FIELDS)} FROM word_lists "  # noqa: S608
        "WHERE guild_id = $1 AND id = $2 FOR UPDATE",
        guild_id,
        list_id,
    )
    return dict(row) if row else None


async def delete_for_guild(guild_id: int) -> int:
    """Delete every list of a server the bot left. How many there were."""
    rows = await pool.get().fetch(
        "DELETE FROM word_lists WHERE guild_id = $1 RETURNING id", guild_id
    )
    return len(rows)


__all__ = [
    "FIELDS",
    "NameTakenError",
    "add",
    "change",
    "delete",
    "delete_for_guild",
    "list_for_guild",
    "locked",
]

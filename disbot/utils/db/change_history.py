"""CRUD for ``change_history`` (migrations 139 and 140).

``before`` and ``after`` are Python values here: the connection turns them into JSONB and
back by itself (:mod:`utils.db.codec`).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

import asyncpg

from utils.db import pool

_ROW = (
    "h.id, h.at, h.actor_id, h.source, h.topic, h.subsystem, h.kind, h.target, "
    "h.before, h.after, h.undo_of"
)


async def add(
    *,
    guild_id: int,
    actor_id: int | None,
    source: str,
    topic: str,
    subsystem: str,
    kind: str,
    target: str,
    before: Any,
    after: Any,
    undo_of: int | None,
    conn: asyncpg.Connection | None = None,
) -> None:
    """Remember one saved change."""
    await (conn if conn is not None else pool.get()).execute(
        """
        INSERT INTO change_history
            (guild_id, actor_id, source, topic, subsystem, kind, target,
             before, after, undo_of)
        VALUES ($1, $2, $3, $4, $5, $6, $7,
                COALESCE($8::jsonb, 'null'::jsonb),
                COALESCE($9::jsonb, 'null'::jsonb), $10)
        """,
        guild_id,
        actor_id,
        source,
        topic,
        subsystem,
        kind,
        target,
        before,
        after,
        undo_of,
    )


class ConflictError(Exception):
    """The reviewed choice changed before its owner could save."""


@dataclass
class Restore:
    """One reviewed write. Any follow-up settings are separate mutations."""

    guild_id: int
    owner: str
    entry: dict[str, Any]
    check: Callable[[asyncpg.Connection, bool], Awaitable[None]]
    committed: bool = False
    delivery_failed: bool = False
    reported: bool = False

    def matches(self, guild_id: int | None, target: str, kind: str) -> bool:
        return (
            self.committed
            and self.guild_id == guild_id
            and self.entry["target"] == target
            and self.entry["kind"] == kind
        )


restore: ContextVar[Restore | None] = ContextVar("history_restore", default=None)


@asynccontextmanager
async def history_transaction(
    guild_id: int, owner: str, *, serialized: str | None = None
) -> AsyncIterator[asyncpg.Connection]:
    """Reuse the owning transaction. Never hold it over cache or event delivery.

    Routing has multiple names for one feature, so serialize its writers per
    guild, including inserts under another name. For single-key upserts and
    multi-key filter values, repeatable read rejects even an insert racing
    a missing row. Never retry a serialization failure without review.
    """
    pending = restore.get()
    if pending and pending.committed:
        pending = None
    if pending and (pending.guild_id != guild_id or pending.owner != owner):
        raise ConflictError
    if pending and owner == "setting":
        # The schema can normalize a legacy spelling, e.g. "070" to "70".
        pending.entry["after"] = serialized
    routing = owner == "routing"
    options = {"isolation": "repeatable_read"} if pending and not routing else {}
    try:
        async with pool.get().acquire() as conn, conn.transaction(**options):
            if routing:
                await conn.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended('routing', $1))",
                    guild_id,
                )
            if pending:
                await pending.check(conn, False)
            yield conn
            if pending:
                await pending.check(conn, True)
                await add(conn=conn, **pending.entry)
    except asyncpg.SerializationError as exc:
        if not pending:
            raise
        raise ConflictError from exc
    if pending:
        pending.committed = True


async def read_current(read: Callable[[asyncpg.Connection], Awaitable[Any]]) -> Any:
    async with pool.transaction() as conn:
        return await read(conn)


async def word_choice(
    conn: asyncpg.Connection, guild_id: int, word: str | None
) -> str | bool | None:
    if word is None:
        return bool(
            await conn.fetchval(
                "SELECT strict FROM wordfilter_config WHERE guild_id=$1 FOR UPDATE",
                guild_id,
            )
        )
    return await conn.fetchval(
        "SELECT word FROM prohibited_words WHERE guild_id=$1 AND word=$2 FOR UPDATE",
        guild_id,
        word,
    )


async def setting(conn: asyncpg.Connection, guild_id: int, key: str) -> str | None:
    return (
        await conn.fetchval(
            "SELECT value FROM guild_settings WHERE guild_id=$1 AND key=$2 FOR UPDATE",
            guild_id,
            key,
        )
        or None
    )


async def binding(
    conn: asyncpg.Connection, guild_id: int, feature: str, name: str
) -> str | None:
    found = await conn.fetchval(
        "SELECT target_id FROM subsystem_bindings WHERE guild_id=$1 "
        "AND subsystem=$2 AND binding_name=$3 FOR UPDATE",
        guild_id,
        feature,
        name,
    )
    return str(found) if found is not None else None


async def place(
    conn: asyncpg.Connection,
    guild_id: int,
    scope: str,
    place_id: int | None,
    *,
    values: bool,
) -> list[asyncpg.Record]:
    if values:
        return await conn.fetch(
            "SELECT name, value FROM filter_place_values WHERE guild_id=$1 "
            "AND scope_type=$2 AND scope_id=$3 ORDER BY name FOR UPDATE",
            guild_id,
            scope,
            place_id,
        )
    return await conn.fetch(
        "SELECT cog_name, enabled FROM command_routing_policy WHERE guild_id=$1 "
        "AND scope_type=$2 AND scope_id IS NOT DISTINCT FROM $3 "
        "ORDER BY updated_at, cog_name FOR UPDATE",
        guild_id,
        scope,
        place_id,
    )


async def page(
    guild_id: int,
    *,
    topic: str | None,
    actor_id: int | None,
    older_than: int | None,
    limit: int,
) -> list[dict[str, Any]]:
    """The newest changes first; ``undone_*`` is who put a change back, if that stands."""
    rows = await pool.get().fetch(
        f"""
        SELECT {_ROW}, u.actor_id AS undone_by, u.at AS undone_at,
               u.id IS NOT NULL AS undone
          FROM change_history h
          LEFT JOIN LATERAL (
            SELECT x.id, x.actor_id, x.at FROM change_history x
             WHERE x.guild_id = h.guild_id AND x.undo_of = h.id
               AND NOT EXISTS (SELECT 1 FROM change_history y WHERE y.guild_id = h.guild_id AND y.undo_of = x.id)
             ORDER BY x.id DESC LIMIT 1
          ) u ON TRUE
         WHERE h.guild_id = $1
           AND ($2::text IS NULL OR h.topic = $2)
           AND ($3::bigint IS NULL OR h.actor_id = $3)
           AND ($4::bigint IS NULL OR h.id < $4)
         ORDER BY h.id DESC
         LIMIT $5
        """,  # noqa: S608 — _ROW is a constant of this module
        guild_id,
        topic,
        actor_id,
        older_than,
        limit,
    )
    return [dict(row) for row in rows]


async def get(guild_id: int, change_id: int) -> dict[str, Any] | None:
    """One change of this server."""
    row = await pool.get().fetchrow(
        f"SELECT {_ROW}, EXISTS (SELECT 1 FROM change_history x "  # noqa: S608
        "WHERE x.guild_id=h.guild_id AND x.undo_of=h.id AND NOT EXISTS ("
        "SELECT 1 FROM change_history y WHERE y.guild_id=h.guild_id AND y.undo_of=x.id"
        ")) AS undone FROM change_history h WHERE h.guild_id = $1 AND h.id = $2",
        guild_id,
        change_id,
    )
    return dict(row) if row else None


async def last_for(
    guild_id: int,
    target: str,
    after_id: int,
    *,
    kinds: list[str],
    keys: list[str] | None,
    conn: asyncpg.Connection | None = None,
) -> dict[str, Any] | None:
    """The newest change of these *kinds* to *target* after *after_id*.

    Features, filters and the AI of one channel share a target. With *keys* the change
    also has to be about one of these choices.
    """
    reader = conn if conn is not None else pool.get()
    row = await reader.fetchrow(
        f"SELECT {_ROW} FROM change_history h "  # noqa: S608
        "WHERE h.guild_id = $1 AND h.target = $2 AND h.id > $3 "
        "AND h.kind = ANY($4::text[]) "
        "AND ($5::text[] IS NULL OR h.after ?| $5::text[]) "
        "ORDER BY h.id DESC LIMIT 1",
        guild_id,
        target,
        after_id,
        kinds,
        keys,
    )
    return dict(row) if row else None


async def people(guild_id: int) -> list[int]:
    """Everybody who changed something in this server."""
    rows = await pool.get().fetch(
        "SELECT DISTINCT actor_id FROM change_history "
        "WHERE guild_id = $1 AND actor_id IS NOT NULL",
        guild_id,
    )
    return [int(row["actor_id"]) for row in rows]


__all__ = ["add", "get", "last_for", "page", "people"]

"""CRUD for ``change_history`` (migrations 139 and 140).

``before`` and ``after`` are Python values here: the connection turns them into JSONB and
back by itself (:mod:`utils.db.codec`).
"""

from __future__ import annotations

from typing import Any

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
) -> None:
    """Remember one saved change."""
    await pool.get().execute(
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
             WHERE x.undo_of = h.id
               AND NOT EXISTS (SELECT 1 FROM change_history y WHERE y.undo_of = x.id)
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
        f"SELECT {_ROW} FROM change_history h WHERE h.guild_id = $1 AND h.id = $2",  # noqa: S608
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
) -> dict[str, Any] | None:
    """The newest change of these *kinds* to *target* after *after_id*.

    Features, filters and the AI of one channel share a target. With *keys* the change
    also has to be about one of these choices.
    """
    row = await pool.get().fetchrow(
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

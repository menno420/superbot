"""Automation — DB primitives (Phase 9g / Track 6 PR 15).

Owns the read/write surface for ``automation_rules`` and
``automation_runs``. Higher-level callers (the
:class:`AutomationMutationPipeline` in Track 6 PR 16, the executor
in Track 6 PR 17, the scheduler in Track 6 PR 18) wrap these
primitives.

Status semantics for ``automation_runs`` (the CHECK of migration 134):

* ``queued``: claimed for one planned moment. Proven not sent.
* ``running``: sending has begun. Never started again, whatever happens.
* ``success`` / ``failure``: sent / refused.
* ``skipped``: a person changed or stopped the rule, or it was a quiet hour.
* ``missed``: the bot could not send it in time.
* ``unknown``: the bot stopped, or the line broke, while sending.

Everything that changes a rule locks the rule's row first and its runs after that, so
two writers never wait for each other. ``updated_at`` moves only when a rule itself
changes, never for the clock's own notes: :func:`begin_sending` uses it to refuse a run
whose rule was changed after it was read.

All write primitives serialise ``trigger_config`` / ``action_config``
/ ``result_summary`` via :func:`json.dumps` because asyncpg's JSONB
codec is not always installed. The DB stores TEXT-encoded JSONB and
the read primitives decode it on the way back out.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import Any

import asyncpg

from utils.db import pool

logger = logging.getLogger("bot.db.automation")

KNOWN_RUN_STATUSES: frozenset[str] = frozenset(
    {"queued", "running", "success", "failure", "skipped", "missed", "unknown"},
)

_RULE = """id, guild_id, name, enabled, trigger_kind, trigger_config,
               action_kind, action_config, schedule, timezone,
               last_run_at, next_run_at, failure_count, last_error,
               paused_reason, created_by, created_at, updated_at"""


@asynccontextmanager
async def _on(conn: asyncpg.Connection | None) -> AsyncIterator[asyncpg.Connection]:
    """The caller's transaction, or a new one."""
    if conn is not None:
        yield conn
        return
    async with pool.transaction() as own:
        yield own


# ---------------------------------------------------------------------------
# Serialisation helpers
# ---------------------------------------------------------------------------


def _encode(value: Any | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return json.dumps(value, default=str)


def _decode(value: Any | None) -> Any | None:
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


# ---------------------------------------------------------------------------
# automation_rules — CRUD
# ---------------------------------------------------------------------------


def _rule(row: Any) -> dict[str, Any]:
    out = dict(row)
    out["trigger_config"] = _decode(out.get("trigger_config")) or {}
    out["action_config"] = _decode(out.get("action_config")) or {}
    return out


async def get_rule(
    rule_id: int,
    *,
    conn: asyncpg.Connection | None = None,
    lock: bool = False,
) -> dict[str, Any] | None:
    """One rule. ``lock`` (inside a transaction) keeps it from changing meanwhile."""
    row = await (conn or pool.get()).fetchrow(
        f"SELECT {_RULE} FROM automation_rules WHERE id = $1"  # noqa: S608
        + (" FOR UPDATE" if lock else ""),
        rule_id,
    )
    return None if row is None else _rule(row)


async def get_rule_by_name(guild_id: int, name: str) -> dict[str, Any] | None:
    row = await pool.get().fetchrow(
        f"SELECT {_RULE} FROM automation_rules "  # noqa: S608
        "WHERE guild_id = $1 AND name = $2",
        guild_id,
        name,
    )
    return None if row is None else _rule(row)


async def list_rules_for_guild(
    guild_id: int,
    *,
    conn: asyncpg.Connection | None = None,
    lock: bool = False,
) -> list[dict[str, Any]]:
    rows = await (conn or pool.get()).fetch(
        f"SELECT {_RULE} FROM automation_rules "  # noqa: S608
        "WHERE guild_id = $1 ORDER BY name" + (" FOR UPDATE" if lock else ""),
        guild_id,
    )
    return [_rule(row) for row in rows]


async def lock_guild(guild_id: int, conn: asyncpg.Connection) -> None:
    """One saver at a time per server, until the transaction ends.

    Without it two tabs could both count 19 posts and make number 20 and 21.
    """
    await conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended('automation_rules', $1))",
        guild_id,
    )


async def insert_rule(
    *,
    guild_id: int,
    name: str,
    trigger_kind: str,
    action_kind: str,
    trigger_config: dict[str, Any] | None = None,
    action_config: dict[str, Any] | None = None,
    schedule: str | None = None,
    timezone: str = "UTC",
    created_by: int | None = None,
    enabled: bool = False,
    next_run_at: datetime | None = None,
    conn: asyncpg.Connection | None = None,
) -> int:
    """Insert a new rule, disabled unless told otherwise. Returns its ``id``."""
    row = await (conn or pool.get()).fetchrow(
        """
        INSERT INTO automation_rules (
            guild_id, name, trigger_kind, trigger_config,
            action_kind, action_config, schedule, timezone, created_by,
            enabled, next_run_at
        )
        VALUES ($1, $2, $3, $4::JSONB, $5, $6::JSONB, $7, $8, $9, $10, $11)
        RETURNING id
        """,
        guild_id,
        name,
        trigger_kind,
        _encode(trigger_config or {}),
        action_kind,
        _encode(action_config or {}),
        schedule,
        timezone,
        created_by,
        enabled,
        next_run_at,
    )
    if row is None:
        raise RuntimeError(
            "automation.insert_rule: RETURNING returned no row.",
        )
    return int(row["id"])


async def update_post(
    rule_id: int,
    guild_id: int,
    *,
    name: str,
    trigger_kind: str,
    trigger_config: dict[str, Any],
    action_config: dict[str, Any],
    timezone: str,
    enabled: bool,
    next_run_at: datetime | None,
    conn: asyncpg.Connection,
) -> None:
    """Write everything a person can change about a post. Failures start at 0 again."""
    await conn.execute(
        """
        UPDATE automation_rules
           SET name = $3, trigger_kind = $4, trigger_config = $5::JSONB,
               action_config = $6::JSONB, timezone = $7,
               enabled = $8, next_run_at = $9,
               paused_reason = NULL, failure_count = 0, last_error = NULL,
               updated_at = NOW()
         WHERE id = $1 AND guild_id = $2
        """,
        rule_id,
        guild_id,
        name,
        trigger_kind,
        _encode(trigger_config),
        _encode(action_config),
        timezone,
        enabled,
        next_run_at,
    )


async def set_enabled(
    rule_id: int,
    guild_id: int,
    enabled: bool,
    *,
    next_run_at: datetime | None = None,
    trigger_config: dict[str, Any] | None = None,
    paused_reason: str | None = None,
    conn: asyncpg.Connection | None = None,
) -> None:
    """The one write that switches a rule on or off, by a person or by the bot.

    On needs ``next_run_at``: without it a timed rule never runs. Off leaves no
    planned moment and drops what was claimed but not sent.
    """
    async with _on(conn) as c:
        await c.execute(
            """
            UPDATE automation_rules
               SET enabled        = $3,
                   next_run_at    = $4,
                   trigger_config = COALESCE($5::JSONB, trigger_config),
                   paused_reason  = $6,
                   failure_count  = CASE WHEN $3 THEN 0 ELSE failure_count END,
                   last_error     = CASE WHEN $3 THEN NULL ELSE last_error END,
                   updated_at     = NOW()
             WHERE id = $1 AND guild_id = $2
            """,
            rule_id,
            guild_id,
            enabled,
            next_run_at if enabled else None,
            _encode(trigger_config),
            None if enabled else paused_reason,
        )
        if not enabled:
            await skip_queued(rule_id, guild_id, conn=c)


async def set_zone(
    rule_id: int,
    guild_id: int,
    timezone: str,
    next_run_at: datetime | None,
    *,
    conn: asyncpg.Connection,
) -> None:
    await conn.execute(
        """
        UPDATE automation_rules
           SET timezone = $3, next_run_at = $4, updated_at = NOW()
         WHERE id = $1 AND guild_id = $2
        """,
        rule_id,
        guild_id,
        timezone,
        next_run_at,
    )


async def record_failure(
    rule_id: int,
    guild_id: int,
    error: str,
    *,
    seen: datetime,
    limit: int,
    reason: str,
) -> tuple[int, bool]:
    """Count one failure; at *limit* in a row switch the rule off for *reason*.

    Returns (failures in a row, switched off). A rule that was changed since it was
    read (``seen``) is left alone, (0, False): the failure was the old version's.
    """
    async with _on(None) as c:
        count = await c.fetchval(
            """
            UPDATE automation_rules
               SET failure_count = failure_count + 1, last_error = $3
             WHERE id = $1 AND guild_id = $2 AND enabled AND updated_at = $4
            RETURNING failure_count
            """,
            rule_id,
            guild_id,
            error[:1024],
            seen,
        )
        if count is None:
            return 0, False
        if count < limit:
            return int(count), False
        await set_enabled(rule_id, guild_id, False, paused_reason=reason, conn=c)
        return int(count), True


async def reset_failure_count(rule_id: int, guild_id: int) -> None:
    """Called after a successful run."""
    await pool.get().execute(
        """
        UPDATE automation_rules
           SET failure_count = 0, last_error = NULL
         WHERE id = $1 AND guild_id = $2 AND failure_count > 0
        """,
        rule_id,
        guild_id,
    )


async def delete_rule(
    rule_id: int,
    guild_id: int,
    *,
    conn: asyncpg.Connection | None = None,
) -> None:
    """Cascades into ``automation_runs`` via the FK."""
    await (conn or pool.get()).execute(
        "DELETE FROM automation_rules WHERE id = $1 AND guild_id = $2",
        rule_id,
        guild_id,
    )


async def delete_rules_for_guild(guild_id: int) -> int:
    """Used by ``guild_lifecycle.teardown``. Returns the number of
    rules deleted.
    """
    result = await pool.get().execute(
        "DELETE FROM automation_rules WHERE guild_id = $1",
        guild_id,
    )
    return _parse_delete_count(result)


# ---------------------------------------------------------------------------
# automation_runs — one planned moment, claimed once and sent at most once
# ---------------------------------------------------------------------------


async def due_rules(
    now: datetime,
    guild_ids: Sequence[int],
    *,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Rules whose planned moment has come. No ``next_run_at`` means: not planned."""
    rows = await pool.get().fetch(
        f"SELECT {_RULE} FROM automation_rules "  # noqa: S608
        "WHERE enabled AND next_run_at <= $1 AND guild_id = ANY($2::BIGINT[]) "
        "ORDER BY next_run_at LIMIT $3",
        now,
        list(guild_ids),
        limit,
    )
    return [_rule(row) for row in rows]


async def _insert_run(
    rule_id: int,
    guild_id: int,
    slot: datetime,
    status: str,
    conn: asyncpg.Connection,
) -> int | None:
    """One row per planned moment. ``None``: that moment already has one."""
    return await conn.fetchval(
        """
        INSERT INTO automation_runs (
            rule_id, guild_id, status, idempotency_key, scheduled_for, finished_at
        )
        VALUES ($1, $2, $3, $4, $5, CASE WHEN $3 <> 'queued' THEN NOW() END)
        ON CONFLICT (idempotency_key) DO NOTHING
        RETURNING id
        """,
        rule_id,
        guild_id,
        status,
        f"rule:{rule_id}:due:{int(slot.timestamp() * 1000)}",
        slot,
    )


async def claim_slot(
    rule_id: int,
    guild_id: int,
    *,
    expected: datetime,
    status: str,
    next_run_at: datetime | None,
    now: datetime,
) -> int | None:
    """Take the planned moment *expected* and plan the next one, together.

    Returns the run, or ``None`` when another bot has it or the rule was changed.
    ``status`` is ``queued``, or why it will not be sent (``missed``, ``skipped``).
    A database error goes up: it does not mean that somebody else has it.
    """
    async with _on(None) as c:
        held = await c.fetchval(
            """
            SELECT 1 FROM automation_rules
             WHERE id = $1 AND guild_id = $2 AND enabled AND next_run_at = $3
               FOR UPDATE SKIP LOCKED
            """,
            rule_id,
            guild_id,
            expected,
        )
        if held is None:
            return None
        run_id = await _insert_run(rule_id, guild_id, expected, status, c)
        await c.execute(
            """
            UPDATE automation_rules SET next_run_at = $3, last_run_at = $4
             WHERE id = $1 AND guild_id = $2
            """,
            rule_id,
            guild_id,
            next_run_at,
            now,
        )
        return run_id


async def record_unsent(
    rule: dict[str, Any],
    status: str,
    *,
    conn: asyncpg.Connection,
) -> None:
    """Note the planned moment of *rule* as ``missed`` or ``skipped``.

    For a change made while that moment is due but not claimed yet: it must not
    disappear without a trace.
    """
    await _insert_run(
        rule["id"],
        rule["guild_id"],
        rule["next_run_at"],
        status,
        conn,
    )


async def skip_queued(
    rule_id: int,
    guild_id: int,
    *,
    conn: asyncpg.Connection,
) -> bool:
    """Drop what was claimed for this rule and is not being sent; whether there was any."""
    dropped = await conn.fetch(
        """
        UPDATE automation_runs SET status = 'skipped', finished_at = NOW()
         WHERE rule_id = $1 AND guild_id = $2 AND status = 'queued'
        RETURNING id
        """,
        rule_id,
        guild_id,
    )
    return bool(dropped)


async def queued_runs(
    guild_ids: Sequence[int],
    *,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Claimed and not sent yet, oldest first."""
    rows = await pool.get().fetch(
        """
        SELECT id, rule_id, guild_id, scheduled_for
          FROM automation_runs
         WHERE status = 'queued' AND scheduled_for IS NOT NULL
           AND guild_id = ANY($1::BIGINT[])
         ORDER BY scheduled_for
         LIMIT $2
        """,
        list(guild_ids),
        limit,
    )
    return [dict(row) for row in rows]


async def begin_sending(
    run_id: int,
    guild_id: int,
    *,
    seen: datetime,
    now: datetime,
    grace: timedelta,
) -> bool:
    """The one gate before sending. ``True`` for exactly one caller, once.

    Refused when the rule is off, gone or changed since it was read (``seen``), or
    when it is too late.
    """
    taken = await pool.get().fetchval(
        """
        UPDATE automation_runs r SET status = 'running', sending_at = $4
          FROM automation_rules a
         WHERE r.id = $1 AND r.guild_id = $2 AND r.status = 'queued'
           AND a.id = r.rule_id AND a.enabled AND a.updated_at = $3
           AND r.scheduled_for >= $4::TIMESTAMPTZ - $5::INTERVAL
        RETURNING r.id
        """,
        run_id,
        guild_id,
        seen,
        now,
        grace,
    )
    return taken is not None


async def finish_run(
    run_id: int,
    guild_id: int,
    *,
    was: Sequence[str],
    status: str,
    message_id: int | None = None,
    result_summary: dict[str, Any] | None = None,
    error: str | None = None,
) -> bool:
    """Close a run that is still in one of the states *was*. ``False``: it was not."""
    if status not in KNOWN_RUN_STATUSES:
        raise ValueError(
            f"status must be one of {sorted(KNOWN_RUN_STATUSES)}, got {status!r}",
        )
    done = await pool.get().fetchval(
        """
        UPDATE automation_runs
           SET status         = $3,
               finished_at    = NOW(),
               message_id     = $4,
               result_summary = COALESCE($5::JSONB, result_summary),
               error          = $6
         WHERE id = $1 AND guild_id = $2 AND status = ANY($7::TEXT[])
        RETURNING id
        """,
        run_id,
        guild_id,
        status,
        message_id,
        _encode(result_summary),
        error[:1024] if error else None,
        list(was),
    )
    return done is not None


async def back_to_queue(
    run_id: int,
    guild_id: int,
    *,
    conn: asyncpg.Connection,
) -> None:
    """Undo :func:`begin_sending` when it is certain that nothing was sent."""
    await conn.execute(
        """
        UPDATE automation_runs SET status = 'queued', sending_at = NULL
         WHERE id = $1 AND guild_id = $2 AND status = 'running'
        """,
        run_id,
        guild_id,
    )


async def settle_old_runs(
    now: datetime,
    *,
    grace: timedelta,
    stuck: timedelta = timedelta(minutes=10),
) -> int:
    """Close what a stopped bot left behind. Returns how many.

    Claimed too long ago: ``missed``. Began sending and never came back: ``unknown``,
    because it may be in the channel.
    """
    result = await pool.get().fetch(
        """
        UPDATE automation_runs
           SET status = CASE status WHEN 'queued' THEN 'missed' ELSE 'unknown' END,
               finished_at = NOW()
         WHERE (status = 'queued' AND scheduled_for < $1::TIMESTAMPTZ - $2::INTERVAL)
            OR (status = 'running' AND sending_at < $1::TIMESTAMPTZ - $3::INTERVAL)
        RETURNING id
        """,
        now,
        grace,
        stuck,
    )
    return len(result)


async def last_runs(
    guild_id: int,
    statuses: Sequence[str] = ("running", "success", "failure", "missed", "unknown"),
    *,
    conn: asyncpg.Connection | None = None,
) -> dict[int, dict[str, Any]]:
    """The newest run of each rule of a server, among *statuses*."""
    rows = await (conn or pool.get()).fetch(
        """
        SELECT DISTINCT ON (rule_id)
               rule_id, id, status, scheduled_for, message_id, result_summary
          FROM automation_runs
         WHERE guild_id = $1 AND status = ANY($2::TEXT[])
           AND scheduled_for IS NOT NULL
         ORDER BY rule_id, scheduled_for DESC
        """,
        guild_id,
        list(statuses),
    )
    return {
        row["rule_id"]: {
            **dict(row),
            "result_summary": _decode(row["result_summary"]) or {},
        }
        for row in rows
    }


async def list_runs_for_rule(
    rule_id: int,
    *,
    limit: int = 20,
) -> list[dict[str, Any]]:
    rows = await pool.get().fetch(
        """
        SELECT id, rule_id, guild_id, status, dry_run, idempotency_key,
               started_at, finished_at, result_summary, error
        FROM automation_runs
        WHERE rule_id = $1
        ORDER BY started_at DESC
        LIMIT $2
        """,
        rule_id,
        limit,
    )
    out: list[dict[str, Any]] = []
    for row in rows:
        rec = dict(row)
        rec["result_summary"] = _decode(rec.get("result_summary")) or {}
        out.append(rec)
    return out


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _parse_delete_count(result: str | None) -> int:
    if not result:
        return 0
    parts = result.split()
    if len(parts) < 2 or parts[0] != "DELETE":
        return 0
    try:
        return int(parts[-1])
    except ValueError:
        return 0


__all__ = [
    "KNOWN_RUN_STATUSES",
    "back_to_queue",
    "begin_sending",
    "claim_slot",
    "delete_rule",
    "delete_rules_for_guild",
    "due_rules",
    "finish_run",
    "get_rule",
    "get_rule_by_name",
    "insert_rule",
    "last_runs",
    "list_rules_for_guild",
    "list_runs_for_rule",
    "lock_guild",
    "queued_runs",
    "record_failure",
    "record_unsent",
    "reset_failure_count",
    "set_enabled",
    "set_zone",
    "settle_old_runs",
    "skip_queued",
    "update_post",
]

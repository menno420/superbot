"""Shared ``audit.action_recorded`` publisher.

Phase 9c.2 — every mutation pipeline that lands a row in an audit log
must also emit the generic ``audit.action_recorded`` event so the
audit-routing subscriber in :mod:`services.server_logging` can render
a single canonical embed to ``logging.audit_channel`` (with mod
fallback).

This module exists to keep the payload contract in one place. Pipelines
import :func:`emit_audit_action` and pass the canonical 11 fields; the
payload sent on the bus is identical regardless of pipeline.

Payload contract (11 fields, all keyword-only):

* ``mutation_id``   — pipeline-issued UUID linking the bus event back
                      to the audit DB row.
* ``subsystem``     — high-level area (``"logging"`` for rollout,
                      ``"settings"`` for settings_mutation, etc.).
* ``mutation_type`` — pipeline-specific verb token
                      (``"set_flag_state"``, ``"upsert_binding"``, …).
* ``target``        — human-resolvable identifier of the thing changed
                      (``"flag:bindings.primary"``, ``"binding:counting"``).
* ``scope``         — ``"global"`` or ``"guild"`` (string; type stays
                      open so future scopes don't require a refactor).
* ``guild_id``      — discord guild ID or ``None`` for global scope.
* ``prev_value``    — string-rendered prior value, or ``None`` for
                      first-time writes.
* ``new_value``     — string-rendered new value, or ``None`` for
                      deletes / clears.
* ``actor_id``      — discord user ID or ``None`` for system/backfill.
* ``actor_type``    — capability-resolver actor type token.
* ``occurred_at``   — ISO-8601 timestamp string serialized from the
                      DB commit ``datetime``.

The helper is failure-safe: if the event bus raises, the exception is
logged with ``exc_info=True`` and the helper returns ``False``.  DB
state is authoritative; a dropped audit event is non-fatal. Callers
do not need to check the return value, but it is provided as a
diagnostic for tests and future metric counters.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

EVT_AUDIT_ACTION_RECORDED = "audit.action_recorded"

logger = logging.getLogger("bot.services.audit_events")


async def emit_audit_action(
    *,
    mutation_id: str,
    subsystem: str,
    mutation_type: str,
    target: str,
    scope: str,
    guild_id: int | None,
    prev_value: str | None,
    new_value: str | None,
    actor_id: int | None,
    actor_type: str,
    occurred_at: datetime,
    record: tuple[Any, Any] | None = None,
) -> bool:
    """Emit ``audit.action_recorded`` for a single mutation.

    A change somebody can put back also goes into the history
    (:mod:`services.change_history`). ``record`` is ``(before, after)`` as stored, for
    an owner whose ``prev_value`` and ``new_value`` are words for a person.

    See module docstring for the payload contract. Returns ``True`` on
    successful emit, ``False`` on bus failure (diagnostic only — the
    caller's DB state is authoritative either way).
    """
    from core.events import bus
    from services import change_history

    before, after = record if record is not None else (prev_value, new_value)
    await change_history.record(
        guild_id=guild_id,
        subsystem=subsystem,
        mutation_type=mutation_type,
        target=target,
        before=before,
        after=after,
        actor_id=actor_id,
        actor_type=actor_type,
    )
    try:
        await bus.emit(
            EVT_AUDIT_ACTION_RECORDED,
            mutation_id=mutation_id,
            subsystem=subsystem,
            mutation_type=mutation_type,
            target=target,
            scope=scope,
            guild_id=guild_id,
            prev_value=prev_value,
            new_value=new_value,
            actor_id=actor_id,
            actor_type=actor_type,
            occurred_at=occurred_at.isoformat(),
        )
    except Exception:
        pending = change_history.restore.get()
        if pending and pending.matches(guild_id, target, mutation_type):
            pending.delivery_failed = True
        logger.exception(
            "audit.action_recorded emission failed for "
            "mutation_id=%s (subsystem=%s, type=%s); DB state is correct, "
            "event lost.",
            mutation_id,
            subsystem,
            mutation_type,
        )
        return False
    return True

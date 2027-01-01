"""Staff-only interrupted expiry review. Never dispatch a Discord role change."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from time import monotonic

from services.audit_events import emit_audit_action
from services.role_cutover import PAUSED, legacy_blocked
from utils.db import role_grants
from utils.member_turns import one_at_a_time

log = logging.getLogger(__name__)


class StaleTimerError(ValueError):
    """The staff view must obtain a fresh review."""


def _positive(value: object) -> bool:
    return type(value) is int and 0 < value < 2**63


async def list_interrupted(
    guild_id: int, *, after: int = 0, limit: int = 25
) -> list[dict]:
    """For an authorized private view. An entry does not prove access."""
    if not _positive(guild_id) or type(after) is not int or not 0 <= after < 2**63:
        raise StaleTimerError("Open the timer list in the original server.")
    if type(limit) is not int or not 1 <= limit <= 25:
        raise StaleTimerError("Request up to 25 timers at a time.")
    if legacy_blocked(guild_id):
        raise StaleTimerError(PAUSED)
    return await role_grants.list_interrupted(guild_id, after, limit)


async def resolve_interrupted(
    row: dict,
    *,
    guild_id: int,
    actor_id: int,
    deadline: float,
    recheck: Callable[[], Awaitable[object]],
) -> bool:
    """Close exactly the reviewed timer. False means audit emission failed after commit.

    The author-bound view supplies a fresh Discord authority and membership
    check that raises on *any* change from the original in-memory preview.
    """
    snapshot = dict(row)
    if (
        snapshot.get("guild_id") != guild_id
        or not _positive(guild_id)
        or not _positive(actor_id)
        or not all(
            _positive(snapshot.get(key))
            for key in ("guild_id", "member_id", "role_id", "grant_id")
        )
    ):
        raise StaleTimerError("Open a new timer review in the original server.")
    await _resolve(
        guild_id, snapshot["member_id"], snapshot, actor_id, deadline, recheck
    )
    try:
        return await emit_audit_action(
            mutation_id=str(uuid.uuid4()),
            subsystem="role",
            mutation_type="retire_interrupted_timer",
            target=f"role:{snapshot['role_id']}",
            scope="guild",
            guild_id=guild_id,
            prev_value=f"Interrupted timer #{snapshot['grant_id']}",
            new_value="Timer closed. No Discord role change requested.",
            actor_id=actor_id,
            actor_type="user",
            occurred_at=datetime.now(tz=timezone.utc),
        )
    except Exception:
        log.exception("Timer closed but audit emission failed in guild %s", guild_id)
        return False


@one_at_a_time
async def _resolve(
    guild_id: int,
    user_id: int,
    snapshot: dict,
    actor_id: int,
    deadline: float,
    recheck: Callable[[], Awaitable[object]],
) -> None:
    def check_scope() -> None:
        if legacy_blocked(guild_id):
            raise StaleTimerError(PAUSED)
        if snapshot["member_id"] != user_id or not monotonic() < deadline:
            raise StaleTimerError("This review expired. Check the timer again.")

    async def verify() -> None:
        check_scope()
        verify_until = monotonic() + 8
        result = await asyncio.wait_for(recheck(), timeout=8)
        # A misbehaving adapter can suppress wait_for's cancellation.
        if result is not None or monotonic() >= verify_until:
            raise StaleTimerError("I couldn't verify this decision.")
        check_scope()

    check_scope()
    if not await role_grants.retire_interrupted(snapshot, actor_id, verify):
        raise StaleTimerError("This timer changed or already closed. Refresh the list.")

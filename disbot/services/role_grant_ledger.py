"""Dormant Q-0293 ledger adapter for the coordinated grant protocol.

A transaction covers one intake or one whole-ticket settlement. Gateway reads
and writes belong to the coordinator and never run with this connection held.
No startup registration, legacy timer interpretation or production conversion.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from services.role_grant_policy import (
    Action,
    Delta,
    Evidence,
    Intent,
    Kind,
    Refusal,
    Snapshot,
    Source,
    Target,
    _valid_evidence,
    plan,
    preflight,
)
from services.role_grants_service import Reservation, _manifest
from utils.db import role_grant_store as store

if TYPE_CHECKING:
    import asyncpg

_Target = tuple[int, int, datetime, int, UUID]
_Change = tuple[str, str, str] | tuple[str, str, str, datetime]
_Step = tuple[_Target, int, _Change, bool | None, bool]


def _original(p: Evidence) -> _Target:
    t = p.intent.target
    return (t.guild_id, t.member_id, t.joined_at, t.role_id, p.intent.enrollment)


def _wire(p: Evidence, held: bool | None) -> _Step:
    step = p.intent
    action = "add" if step.action is Action.GRANT else step.action.value
    if step.action is Action.RELEASE and step.deadline is not None:
        action = "expire"
    kind, key = step.source.kind.value, step.source.key
    change: _Change = (action, kind, key)
    if step.deadline is not None:
        change = (action, kind, key, step.deadline)
    return (_original(p), step.expected_revision, change, held, step.exclusive_exit)


def _identity(p: Evidence) -> str:
    return json.dumps(
        [p.actor_id, p.authority.value, p.config_revision, str(p.intent.enrollment)]
    )


def _canonical(producers: tuple[Evidence, ...]) -> bool:
    if type(producers) is not tuple or not 1 <= len(producers) <= 25:
        return False
    if any(type(p) is not Evidence or not _valid_evidence(p) for p in producers):
        return False
    try:
        request = _manifest(producers)
    except ValueError:
        return False
    return request.intents == tuple(p.intent for p in producers)


def decide(
    role_step: _Step,
    revision: int,
    revoked: bool,
    sources: Iterable[tuple[str, str]],
) -> str | None:
    """Apply the shared policy to the source rows locked by storage."""
    target, expected, change, held, exclusive = role_step
    if type(held) is not bool or type(revoked) is not bool or type(revision) is not int:
        return None
    guild, member, joined, role, enrollment = target
    action, kind, key = change[:3]
    deadline = change[3] if len(change) == 4 else None
    if action not in {"add", "release", "expire", "recalculate", "revoke", "restore"}:
        return None
    if action == "expire" and deadline is None:
        return None
    if len(change) == 4 and (deadline is None or action not in {"add", "expire"}):
        return None
    try:
        step = Intent(
            Target(guild, member, joined, role),
            enrollment,
            expected,
            Action({"add": "grant", "expire": "release"}.get(action, action)),
            Source(Kind(kind), key),
            exclusive,
            deadline,
        )
        before = frozenset(Source(Kind(k), v) for k, v in sources)
    except (ValueError, TypeError, OverflowError):
        return None
    decision = plan(
        Snapshot(step.target, revision, before, revoked),
        target=step.target,
        expected_revision=expected,
        held=held,
        action=step.action,
        source=step.source,
        exclusive_exit=exclusive,
    )
    return None if isinstance(decision, Refusal) else decision.discord.value


class GrantLedgerStore:
    """Implement GrantLedger over an explicitly supplied pool."""

    identity = staticmethod(_identity)

    def __init__(self, db: asyncpg.Pool) -> None:
        self.db = db

    async def guard(
        self, conn: asyncpg.Connection, producers: tuple[Evidence, ...]
    ) -> bool:
        """Specialized adapters can lock additional source witnesses here."""
        return True

    async def reserve(
        self,
        producers: tuple[Evidence, ...],
        held: tuple[bool, ...] | None,
        now: datetime,
    ) -> Reservation | str:
        """Only creation of the entire reservation can authorize dispatch."""
        if not _canonical(producers):
            return "blocked"
        if held is not None and (
            type(held) is not tuple
            or len(held) != len(producers)
            or any(type(value) is not bool for value in held)
        ):
            return "blocked"
        event = producers[0].event
        # The coordinator has already checked independent observations. Repeat
        # the policy and clock check so a deadline passing before intake fails.
        if held is not None and any(
            preflight(p, p, authorized=True, held=value, now=now) is None
            for p, value in zip(producers, held, strict=True)
        ):
            held = None
        async with self.db.acquire() as conn, conn.transaction():
            if await self.guard(conn, producers) is not True:
                held = None
            steps = [
                _wire(p, None if held is None else held[i])
                for i, p in enumerate(producers)
            ]
            status = await store.reserve(conn, event, steps, now, decide)
            if status in {"pending", "confirmed", "aborted"}:
                for p in producers:
                    if (
                        await store.matches(
                            conn, _original(p), event, self.identity(p), None
                        )
                        is not True
                    ):
                        return "mismatch"
            if status != "reserved":
                return status
            if held is None:
                raise RuntimeError("Cannot reserve without authenticated observations")
            deltas = []
            for p in producers:
                change = await store.bind(conn, _original(p), event, self.identity(p))
                deltas.append(Delta(change))
            await store.record_evidence(conn, _original(producers[0])[:3], event)
            return Reservation(producers, tuple(deltas))

    async def _check(self, conn: asyncpg.Connection, ticket: Reservation) -> bool:
        if (
            type(ticket) is not Reservation
            or not _canonical(ticket.producers)
            or type(ticket.deltas) is not tuple
            or len(ticket.deltas) != len(ticket.producers)
            or any(type(change) is not Delta for change in ticket.deltas)
        ):
            return False
        first = ticket.producers[0]
        guild, member, joined, _, generation = _original(first)
        steps = [_wire(p, False) for p in ticket.producers]
        if (
            await store.pending(
                conn, (guild, member, joined, generation), first.event, steps
            )
            is not True
        ):
            return False
        if await self.guard(conn, ticket.producers) is not True:
            return False
        for p, change in zip(ticket.producers, ticket.deltas, strict=True):
            if (
                await store.matches(
                    conn, _original(p), p.event, self.identity(p), change.value
                )
                is not True
            ):
                return False
        return True

    async def pending(self, reservation: Reservation) -> bool:
        """Recheck the complete manifest before dispatch."""
        async with self.db.acquire() as conn, conn.transaction():
            return await self._check(conn, reservation)

    async def confirm(self, reservation: Reservation) -> bool:
        """Roll back every edit if a single step cannot settle."""
        async with self.db.acquire() as conn, conn.transaction():
            if not await self._check(conn, reservation):
                return False
            for p in reservation.producers:
                status = await store.finish(
                    conn, _original(p), p.event, self.identity(p)
                )
                if status != "confirmed":
                    raise RuntimeError("Cannot settle only part of a role change")
            return True

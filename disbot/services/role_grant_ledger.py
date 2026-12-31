"""Dormant Q-0293 ledger adapter for the coordinated grant protocol.

A transaction covers one intake or one whole-ticket settlement. Gateway reads
and writes belong to the coordinator and never run with this connection held.
No startup registration, legacy timer interpretation or production conversion.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Iterable
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from services.role_earned_grants import EarnedCrossing
from services.role_earned_intake import load_crossing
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
from services.role_menu_grants import MenuRead, _producers, _valid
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

    def identity(self, p: Evidence) -> str:
        return _identity(p)

    def __init__(self, db: asyncpg.Pool) -> None:
        self.db = db

    async def guard(
        self, conn: asyncpg.Connection, producers: tuple[Evidence, ...]
    ) -> bool:
        """Specialized adapters can lock additional source witnesses here."""
        return all(
            p.intent.source.kind is not Kind.MENU
            and not (
                p.intent.source.kind in (Kind.XP, Kind.TENURE)
                and p.intent.action is Action.GRANT
            )
            for p in producers
        )

    async def _confirmed_replay(
        self, conn: asyncpg.Connection, producer: Evidence
    ) -> bool:
        return False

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
            held = None
        event = producers[0].event
        # The coordinator has already checked independent observations. Repeat
        # the policy and clock check so a deadline passing before intake fails.
        if held is not None and any(
            preflight(p, p, authorized=True, held=value, now=now) is None
            for p, value in zip(producers, held, strict=True)
        ):
            held = None
        async with self.db.acquire() as conn, conn.transaction():
            if held == (True,) and await self._confirmed_replay(conn, producers[0]):
                return "confirmed"
            if await self.guard(conn, producers) is not True:
                held = None
            steps = tuple(
                _wire(p, None if held is None else held[i])
                for i, p in enumerate(producers)
            )
            status = await store.reserve_batch(
                conn,
                event,
                steps,
                now,
                decide,
                tuple(self.identity(p) for p in producers),
            )
            if isinstance(status, str):
                return status
            if held is None or len(status) != len(producers):
                raise RuntimeError("Invalid grant reservation")
            return Reservation(producers, tuple(Delta(change) for change in status))

    async def _check(
        self, conn: asyncpg.Connection, ticket: Reservation, *, settle: bool = False
    ) -> bool:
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
        steps = tuple(_wire(p, False) for p in ticket.producers)
        if await self.guard(conn, ticket.producers) is not True:
            return False
        check = store.finish_batch if settle else store.check_batch
        return await check(
            conn,
            (guild, member, joined, generation),
            first.event,
            steps,
            tuple(self.identity(p) for p in ticket.producers),
            tuple(delta.value for delta in ticket.deltas),
        )

    async def pending(self, reservation: Reservation) -> bool:
        """Recheck the complete manifest before dispatch."""
        async with self.db.acquire() as conn, conn.transaction():
            return await self._check(conn, reservation)

    async def confirm(self, reservation: Reservation) -> bool:
        """Roll back every edit if a single step cannot settle."""
        async with self.db.acquire() as conn, conn.transaction():
            return await self._check(conn, reservation, settle=True)


class EarnedLedger(GrantLedgerStore):
    """Lock a committed crossing and current eligibility at every ledger boundary.

    The reader locks the current configuration, exemption and progress rows
    on this connection. It never consults Discord or creates a crossing.
    """

    def __init__(
        self,
        db: asyncpg.Pool,
        crossing: EarnedCrossing,
        lock_eligibility: Callable[
            [asyncpg.Connection, EarnedCrossing], Awaitable[bool]
        ],
    ) -> None:
        super().__init__(db)
        self.crossing = crossing
        self.lock_eligibility = lock_eligibility

    def identity(self, p: Evidence) -> str:
        c = self.crossing
        if not c.crossed():
            return '"invalid"'
        return json.dumps(
            [json.loads(_identity(p)), c.previous, c.current, c.threshold]
        )

    async def _confirmed_replay(
        self, conn: asyncpg.Connection, producer: Evidence
    ) -> bool:
        """Only report the last exact receipt. Never issue another permit."""
        c = self.crossing
        if not c.crossed():
            return False
        try:
            expected = c.evidence()
        except (ValueError, OverflowError):
            return False
        if not _valid_evidence(expected) or producer != expected:
            return False
        target = _original(producer)
        receipt = (
            target,
            c.event,
            c.revision,
            self.identity(producer),
            c.kind.value,
            producer.intent.source.key,
        )
        if not await store.latest_earned_receipt(conn, *receipt):
            return False
        if await self.lock_eligibility(conn, c) is not True:
            return False
        if not await store._lock_member(conn, store._membership(target)):
            return False
        return (
            not await store._needs_review(conn, target[:3])
            and not await store._pending(conn, target[:3])
            and await store.latest_earned_receipt(conn, *receipt) is True
        )

    async def guard(
        self, conn: asyncpg.Connection, producers: tuple[Evidence, ...]
    ) -> bool:
        c = self.crossing
        if len(producers) != 1 or not c.crossed():
            return False
        try:
            expected = c.evidence()
        except (ValueError, OverflowError):
            return False
        if not _valid_evidence(expected) or producers != (expected,):
            return False
        # Match the producer's lock order. Reject unbound input before
        # asking the progression reader to lock any rows.
        if await load_crossing(conn, c.event) != c:
            return False
        if await self.lock_eligibility(conn, c) is not True:
            return False
        scope = store._membership(_original(expected))
        if not await store._lock_member(conn, scope):
            return False
        return await load_crossing(conn, c.event) == c


class MenuLedger(GrantLedgerStore):
    """Bind the full authenticated submission and lock its publication revision.

    lock_post is a database-only reader on this same transaction. It must
    compare the post, menu configuration, complete option set and sealed
    submission. No Discord request belongs inside it.
    """

    def __init__(
        self,
        db: asyncpg.Pool,
        read: MenuRead,
        lock_post: Callable[[asyncpg.Connection, MenuRead], Awaitable[bool]],
    ) -> None:
        super().__init__(db)
        self.read = read
        self.lock_post = lock_post

    def identity(self, p: Evidence) -> str:
        selection = self.read.selection
        options = [
            [
                s.target.role_id,
                s.revision,
                s.revoked,
                sorted((source.kind.value, source.key) for source in s.sources),
            ]
            for s in selection.options
        ]
        return json.dumps(
            [
                json.loads(_identity(p)),
                selection.channel_id,
                selection.message_id,
                selection.exclusive,
                selection.max_roles,
                selection.verify_only,
                selection.style,
                options,
                sorted(selection.chosen),
                sorted(self.read.held),
            ]
        )

    def _scope(self):
        menu = self.read.selection
        if (
            type(menu.options) is not tuple
            or not 1 <= len(menu.options) <= 25
            or type(menu.actor_id) is not int
            or not isinstance(menu.event, UUID)
            or not menu.event.int
            or not isinstance(menu.enrollment, UUID)
            or not menu.enrollment.int
            or any(
                not isinstance(s, Snapshot)
                or not isinstance(s.target, Target)
                or s.target.member_id != menu.actor_id
                for s in menu.options
            )
            or len({(s.target.guild_id, s.target.joined_at) for s in menu.options}) != 1
        ):
            return None
        target = menu.options[0].target
        return target.guild_id, target.member_id, target.joined_at, menu.enrollment

    async def guard(
        self, conn: asyncpg.Connection, producers: tuple[Evidence, ...]
    ) -> bool:
        scope = self._scope()
        if scope is None or not _valid(self.read) or _producers(self.read) != producers:
            return False
        menu = self.read.selection
        if await store.menu_scope(conn, scope, menu.event) not in {"known", "new"}:
            return False
        key = menu.source.key
        if (
            not key.isascii()
            or not key.isdecimal()
            or len(key) > 19
            or not 0 < int(key) < 2**63
            or key != str(int(key))
        ):
            return False
        mode = (
            "unique" if menu.exclusive else "verify" if menu.verify_only else "normal"
        )
        publication = (
            scope[0],
            menu.channel_id,
            menu.message_id,
            mode,
            menu.max_roles,
            menu.style,
            tuple(s.target.role_id for s in menu.options),
        )
        if not await store.publication_matches(conn, int(key), publication):
            return False
        if await self.lock_post(conn, self.read) is not True:
            return False
        expected = {
            s.target.role_id: (
                s.revision,
                s.revoked,
                {(v.kind.value, v.key) for v in s.sources},
            )
            for s in menu.options
        }
        return await store.menu_options_match(conn, scope, expected)

    async def close(self, outcome: str) -> str:
        """A no-op must still be valid at commit. Refusals never create grants."""
        scope = self._scope()
        if scope is None:
            return "blocked"
        event = self.read.selection.event
        async with self.db.acquire() as conn, conn.transaction():
            status = await store.menu_scope(conn, scope, event)
            if status == "known":
                return "sealed"
            if status not in {"new", "busy"}:
                return status
            if outcome == "unchanged" and not await self.guard(conn, ()):
                outcome = "review"
            if not await store.seal_menu(conn, scope, event):
                return "review"
            allowed = {"blocked", "unchanged", *(r.value for r in Refusal)}
            return outcome if outcome in allowed else "blocked"

"""Dormant Q-0293 adapter for a complete linked role-menu submission.

No Discord or storage implementation is installed. A producer seals the whole
submission before intake. Never rebuild a replay from today's menu or roles.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from services.role_grant_policy import (
    HOLDER,
    Action,
    Delta,
    Evidence,
    Intent,
    Kind,
    Refusal,
    Snapshot,
    Source,
    Target,
    menu_changes,
    plan,
)
from services.role_grant_recovery import DeliveryProof, _recover_bound
from services.role_grants_service import (
    GrantLedger,
    Observation,
    PendingCheck,
    RecheckingGateway,
    Reservation,
    coordinate_grants,
)


@dataclass(frozen=True)
class MenuSelection:
    """Original event, including every option in publication order."""

    event: UUID
    enrollment: UUID
    actor_id: int
    source: Source
    revision: int
    channel_id: int
    message_id: int
    exclusive: bool
    options: tuple[Snapshot, ...]
    chosen: frozenset[int]
    style: str
    max_roles: int = 0
    verify_only: bool = False


@dataclass(frozen=True)
class MenuRead:
    """Held contains only observed role IDs in this menu, never inferred grants."""

    selection: MenuSelection
    held: frozenset[int]
    authorized: bool


class MenuPort(Protocol):
    async def read(self, event: UUID) -> MenuRead | None:
        """Refresh all IDs, membership, permissions and committed sources.

        Compare against the sealed selection. Only this event's own pending
        flag may be excluded. No name matching or fallback to stale evidence.
        """
        ...

    def bind(self, original: MenuRead) -> GrantLedger:
        """Require the entire sealed selection in reserve, pending and confirm.

        Lock every option, including unchanged siblings. Compare the original
        event payload on replay and validate revisions in each transaction.
        """
        ...

    async def close(self, original: MenuRead, outcome: str) -> str:
        """Seal refusals/no-ops under the same locks, never overwrite a replay."""
        ...

    async def apply(self, original: Evidence, delta: Delta) -> bool:
        """Dispatch the exact role ID once after final authorization."""
        ...


def _valid(read: MenuRead) -> bool:
    if not isinstance(read, MenuRead) or not isinstance(read.selection, MenuSelection):
        return False
    selected = read.selection
    if not (
        read.authorized is True
        and type(read.held) is frozenset
        and type(selected.chosen) is frozenset
        and type(selected.exclusive) is bool
        and type(selected.verify_only) is bool
        and not (selected.verify_only and selected.exclusive)
        and type(selected.style) is str
        and selected.style in ("button", "dropdown")
        and type(selected.max_roles) is int
        and 0 <= selected.max_roles <= 25
        and type(selected.options) is tuple
        and 1 <= len(selected.options) <= 25
        and isinstance(selected.source, Source)
        and selected.source.kind is Kind.MENU
        and all(
            isinstance(v, UUID) and v.int for v in (selected.event, selected.enrollment)
        )
    ):
        return False
    ids = (
        selected.actor_id,
        selected.revision,
        selected.channel_id,
        selected.message_id,
        *read.held,
        *selected.chosen,
    )
    if any(type(n) is not int or not 0 < n < 2**63 for n in ids):
        return False
    if any(
        not isinstance(s, Snapshot) or not isinstance(s.target, Target)
        for s in selected.options
    ):
        return False
    if not read.held <= {s.target.role_id for s in selected.options}:
        return False
    return all(
        state.target.member_id == selected.actor_id
        and type(state.sources) is frozenset
        and all(isinstance(source, Source) for source in state.sources)
        and type(state.revision) is int
        and 0 <= state.revision < 2**63 - 1
        and state.pending is False
        and type(state.revoked) is bool
        and not (state.revoked and state.sources)
        for state in selected.options
    )


@dataclass
class _MenuGateway(RecheckingGateway):
    port: MenuPort
    selection: MenuSelection
    expected: frozenset[int]

    async def matches(self) -> bool:
        current = await self.port.read(self.selection.event)
        return (
            current is not None
            and _valid(current)
            and current.selection == self.selection
            and current.held == self.expected
        )

    async def observe(self, original: Evidence) -> Observation | None:
        if not await self.matches():
            return None
        return Observation(
            original, True, original.intent.target.role_id in self.expected
        )

    async def apply(
        self, original: Evidence, delta: Delta, *, pending: PendingCheck | None = None
    ) -> bool:
        if not await self.matches():
            return False
        if pending is not None and await pending() is not True:
            return False
        if await self.port.apply(original, delta) is not True:
            return False
        role_id = original.intent.target.role_id
        if delta is Delta.ADD:
            self.expected |= frozenset({role_id})
        else:
            self.expected -= frozenset({role_id})
        return True


def _producers(original: MenuRead) -> tuple[Evidence, ...] | Refusal:
    """Recreate the same canonical requests for intake and receipt recovery."""
    selected = original.selection
    chosen = selected.chosen
    owned = {s.target.role_id for s in selected.options if selected.source in s.sources}
    if selected.verify_only:
        chosen = chosen.union(owned)
    # Other sources still consume capacity on add-only menus. They
    # never become menu selections simply because they are present.
    occupied = chosen | original.held if selected.verify_only else chosen
    if selected.max_roles and len(occupied) > selected.max_roles and chosen - owned:
        return Refusal.INVALID
    changes = menu_changes(
        selected.source,
        selected.options,
        chosen,
        exclusive=selected.exclusive,
        held=original.held,
    )
    if isinstance(changes, Refusal):
        return changes
    if any(state.revoked for state, _ in changes):
        return Refusal.REVOKED
    return tuple(
        Evidence(
            selected.event,
            Intent(
                state.target,
                selected.enrollment,
                state.revision,
                action,
                selected.source,
                exclusive_exit=selected.exclusive and action is Action.RELEASE,
            ),
            selected.revision,
            HOLDER,
            selected.actor_id,
        )
        for state, action in sorted(changes, key=lambda pair: pair[0].target.role_id)
    )


async def submit_menu(original: MenuRead, port: MenuPort) -> str:
    """Only changed sources become intents. Every sibling remains a guard."""
    if not isinstance(original, MenuRead) or not isinstance(
        original.selection, MenuSelection
    ):
        return "blocked"
    if not _valid(original):
        return await port.close(original, "blocked")
    producers = _producers(original)
    if isinstance(producers, Refusal):
        return await port.close(original, producers.value)
    gateway = _MenuGateway(port, original.selection, original.held)
    if not producers:
        outcome = "unchanged" if await gateway.matches() else "review"
        return await port.close(original, outcome)
    return await coordinate_grants(producers, port.bind(original), gateway)


async def recover_menu(
    original: MenuRead,
    ticket: Reservation,
    port: MenuPort,
    verify: Callable[[], Awaitable[tuple[DeliveryProof, ...] | None]],
) -> str:
    """Bind the pending ledger and fresh observations to one sealed submission.

    Load original from authenticated intake. The current post is not the
    original. Unchanged siblings must retain exactly their prior state.
    """
    if not _valid(original):
        return "review"
    producers = _producers(original)
    if (
        isinstance(producers, Refusal)
        or not producers
        or type(ticket) is not Reservation
        or ticket.producers != producers
        or type(ticket.deltas) is not tuple
        or len(ticket.deltas) != len(producers)
    ):
        return "review"
    options = {s.target.role_id: s for s in original.selection.options}
    expected = set(original.held)
    for producer, delta in zip(producers, ticket.deltas, strict=True):
        step = producer.intent
        role_id = step.target.role_id
        decision = plan(
            options[role_id],
            target=step.target,
            expected_revision=step.expected_revision,
            held=role_id in original.held,
            action=step.action,
            source=step.source,
            exclusive_exit=step.exclusive_exit,
        )
        if isinstance(decision, Refusal) or decision.discord is not delta:
            return "review"
        if delta is Delta.ADD:
            expected.add(role_id)
        elif delta is Delta.REMOVE:
            expected.discard(role_id)
        elif delta is not Delta.KEEP:
            return "review"
    gateway = _MenuGateway(port, original.selection, frozenset(expected))
    return await _recover_bound(ticket, port.bind(original), gateway, verify)

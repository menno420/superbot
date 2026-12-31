"""Dormant Q-0293 adapter for a complete linked role-menu submission.

No Discord or storage implementation is installed. A producer seals the whole
submission before intake. Never rebuild a replay from today's menu or roles.
"""

from __future__ import annotations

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
)
from services.role_grants_service import GrantLedger, Observation, coordinate_grants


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
class _MenuGateway:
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

    async def apply(self, original: Evidence, delta: Delta) -> bool:
        if await self.port.apply(original, delta) is not True:
            return False
        role_id = original.intent.target.role_id
        if delta is Delta.ADD:
            self.expected |= frozenset({role_id})
        else:
            self.expected -= frozenset({role_id})
        return True


async def submit_menu(original: MenuRead, port: MenuPort) -> str:
    """Only changed sources become intents. Every sibling remains a guard."""
    if not isinstance(original, MenuRead) or not isinstance(
        original.selection, MenuSelection
    ):
        return "blocked"
    selected = original.selection
    if not _valid(original):
        return await port.close(original, "blocked")
    changes = menu_changes(
        selected.source,
        selected.options,
        selected.chosen,
        exclusive=selected.exclusive,
        held=original.held,
    )
    if isinstance(changes, Refusal):
        return await port.close(original, changes.value)
    if any(state.revoked for state, _ in changes):
        return await port.close(original, Refusal.REVOKED.value)
    gateway = _MenuGateway(port, selected, original.held)
    if not changes:
        outcome = "unchanged" if await gateway.matches() else "review"
        return await port.close(original, outcome)
    producers = tuple(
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
        for state, action in changes
    )
    return await coordinate_grants(producers, port.bind(original), gateway)

"""Dormant Q-0293 intake for a single source event on one exact membership.

Persist the original event before queueing. Live source readers, role writers
and migration are deliberately absent. No role list can establish provenance.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import KW_ONLY, dataclass
from typing import Protocol
from uuid import UUID

from services.role_grant_policy import (
    ALLOWED,
    HOLDER,
    Action,
    Authority,
    Delta,
    Evidence,
    Intent,
    Kind,
    Source,
    Target,
    _valid_evidence,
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
from utils.emoji_tokens import _CLUSTER


def _identifier(value: int | None) -> str:
    if type(value) is not int or not 0 < value < 2**63:
        raise ValueError("Missing or invalid producer ID.")
    return str(value)


def _emoji(value: str | None) -> str:
    """Accept normalized Unicode or a stable custom ID, never a custom name."""
    if (
        type(value) is not str
        or not 1 <= len(value) <= 100
        or not unicodedata.is_normalized("NFC", value)
        or any(c.isspace() or c in "<>" for c in value)
    ):
        raise ValueError("Missing or ambiguous reaction.")
    if value.startswith("custom/"):
        key = value.removeprefix("custom/")
        if not key.isdecimal() or key != _identifier(int(key)):
            raise ValueError("Invalid custom emoji ID.")
    elif not (
        _CLUSTER.fullmatch(value)
        or re.fullmatch(r"[\U0001f1e6-\U0001f1ff]{2}|[0-9#*]\ufe0f?\u20e3", value)
    ):
        raise ValueError("A reaction needs a Unicode emoji or custom ID.")
    return value


@dataclass(frozen=True)
class GrantEvent:
    """Source IDs never change on replay. A rebind needs a new generation.

    Pair a rule's grant and release using the same stable rule and action IDs.
    A staff decision, entry rule or adventure entitlement has its own ID.
    For reactions source_id is the binding generation, not a mutable label.
    """

    event: UUID
    target: Target
    enrollment: UUID
    revision: int
    kind: Kind
    action: Action
    source_id: int
    config_revision: int
    actor_id: int
    _: KW_ONLY
    action_id: int | None = None
    message_id: int | None = None
    emoji: str | None = None

    def _source(self) -> Source:
        key = _identifier(self.source_id)
        if self.kind is Kind.RULE:
            key += f":{_identifier(self.action_id)}"
        elif self.action_id is not None:
            raise ValueError("Unexpected action ID.")
        if self.kind is Kind.REACTION:
            key += f":{_identifier(self.message_id)}:{_emoji(self.emoji)}"
        elif self.message_id is not None or self.emoji is not None:
            raise ValueError("Unexpected reaction binding.")
        return Source(self.kind, key)

    def evidence(self) -> Evidence:
        """Use the shared action policy, never a producer-supplied privilege."""
        if (
            self.kind
            not in (
                Kind.REACTION,
                Kind.RULE,
                Kind.STAFF,
                Kind.WELCOME,
                Kind.ADVENTURE,
            )
            or type(self.action) is not Action
        ):
            raise ValueError("Unsupported grant event.")
        authority = ALLOWED[self.kind].get(self.action)
        if authority is None:
            raise ValueError("Unsupported source action.")
        intent = Intent(
            self.target, self.enrollment, self.revision, self.action, self._source()
        )
        result = Evidence(
            self.event, intent, self.config_revision, authority, self.actor_id
        )
        if not _valid_evidence(result) or (
            authority is HOLDER and self.actor_id != self.target.member_id
        ):
            raise ValueError("Invalid event or actor.")
        return result


@dataclass(frozen=True)
class EventRead:
    """A fresh source-specific decision, including reaction presence if applicable."""

    original: GrantEvent
    authority: Authority
    authorized: bool
    eligible: bool
    held: bool
    reaction_present: bool | None = None


class EventPort(Protocol):
    async def read(self, event: UUID) -> EventRead | None:
        """Resolve the event independently by ID on every call.

        Verify the join and enrollment, actor, hierarchy, role and source
        revision. Eligibility includes ordered reaction state, exact rule
        occurrence, staff decision or current entry entitlement. A lookup
        failure is never evidence of a removed reaction.
        """
        ...

    async def apply(self, original: Evidence, delta: Delta) -> bool:
        """Apply once to the verified role and member, returning exact success."""
        ...


def _evidence(event: GrantEvent) -> Evidence | None:
    if type(event) is not GrantEvent:
        return None
    try:
        return event.evidence()
    except (ValueError, TypeError, OverflowError):
        return None


@dataclass(frozen=True)
class _EventGateway(RecheckingGateway):
    port: EventPort

    async def observe(self, original: Evidence) -> Observation | None:
        current = await self.port.read(original.event)
        if (
            type(current) is not EventRead
            or current.authority is not original.authority
            or current.authorized is not True
            or current.eligible is not True
            or type(current.held) is not bool
            or _evidence(current.original) != original
        ):
            return None
        step = original.intent
        presence = (
            step.action is Action.GRANT if step.source.kind is Kind.REACTION else None
        )
        if current.reaction_present is not presence:
            return None
        return Observation(original, True, current.held)

    async def apply(
        self, original: Evidence, delta: Delta, *, pending: PendingCheck | None = None
    ) -> bool:
        adding = original.intent.action in (Action.GRANT, Action.RESTORE)
        if delta is not (Delta.ADD if adding else Delta.REMOVE):
            return False
        # Re-read after the final pending check, which can wait on a lock.
        current = await self.observe(original)
        if current is None or current.held is adding:
            return False
        if pending is not None and await pending() is not True:
            return False
        return await self.port.apply(original, delta)


async def submit_event(
    original: GrantEvent, ledger: GrantLedger, port: EventPort
) -> str:
    """Submit one sealed event. Only a new reservation may cause a mutation."""
    producer = _evidence(original)
    if producer is None:
        return "blocked"
    return await coordinate_grants((producer,), ledger, _EventGateway(port))


async def recover_event(
    original: GrantEvent,
    ticket: Reservation,
    ledger: GrantLedger,
    port: EventPort,
    verify: Callable[[], Awaitable[tuple[DeliveryProof, ...] | None]],
) -> str:
    """Require the original event, independent proof and fresh eligibility."""
    producer = _evidence(original)
    if (
        producer is None
        or type(ticket) is not Reservation
        or ticket.producers != (producer,)
    ):
        return "review"
    return await _recover_bound(ticket, ledger, _EventGateway(port), verify)

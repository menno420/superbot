"""Dormant Q-0293 expiry adapter. Never synthesize a join from a legacy timer.

The scheduler must persist one event per expiry attempt and keep the original
source readable through settlement. Renewal changes its deadline and revision.
The ledger remains responsible for checking that source under the target lock.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from services.role_grant_policy import (
    Action,
    Authority,
    Delta,
    Evidence,
    Intent,
    Kind,
    Source,
    Target,
    preflight,
)
from services.role_grant_recovery import DeliveryProof, _recover_bound
from services.role_grants_service import (
    GrantGateway,
    GrantLedger,
    Observation,
    PendingCheck,
    RecheckingGateway,
    Reservation,
    coordinate_grants,
    dispatch_once,
)


@dataclass(frozen=True)
class TimerExpiry:
    """Bind the due event to an authenticated enrollment, source and deadline."""

    event: UUID
    target: Target
    enrollment: UUID
    revision: int
    source: Source
    deadline: datetime
    config_revision: int
    actor_id: int

    def evidence(self) -> Evidence:
        """Build a system release only. A missing deadline must never mean early exit."""
        step = Intent(
            self.target,
            self.enrollment,
            self.revision,
            Action.RELEASE,
            self.source,
            deadline=self.deadline,
        )
        if (
            step.source.kind is not Kind.TIMER
            or step.deadline is None
            or step.deadline <= step.target.joined_at
            or not isinstance(self.event, UUID)
            or not self.event.int
            or any(
                type(i) is not int or not 0 < i < 2**63
                for i in (self.config_revision, self.actor_id)
            )
        ):
            raise ValueError("Incomplete timer expiry.")
        return Evidence(
            self.event, step, self.config_revision, Authority.SYSTEM, self.actor_id
        )


_ReadTimer = Callable[[Target, Source], Awaitable[TimerExpiry | None]]


@dataclass(frozen=True)
class _ExpiryGateway(RecheckingGateway):
    gateway: GrantGateway
    read_current: _ReadTimer
    clock: Callable[[], datetime]

    async def _matches(self, original: Evidence) -> bool:
        step = original.intent
        current = await self.read_current(step.target, step.source)
        if not isinstance(current, TimerExpiry):
            return False
        try:
            return current.evidence() == original
        except (ValueError, OverflowError):
            return False

    async def observe(self, original: Evidence) -> Observation | None:
        """Require both the provider's live authorization and the exact timer."""
        if not await self._matches(original):
            return None
        return await self.gateway.observe(original)

    async def apply(
        self, original: Evidence, delta: Delta, *, pending: PendingCheck | None = None
    ) -> bool:
        """The underlying writer must check Discord authority at dispatch."""
        if delta is not Delta.REMOVE:
            return False
        current = await self.observe(original)
        if (
            current is None
            or current.held is not True
            or preflight(
                original,
                current.evidence,
                authorized=current.authorized,
                held=current.held,
                now=self.clock(),
            )
            is None
        ):
            return False
        return await dispatch_once(self.gateway, original, delta, pending)


async def expire_timer(
    expiry: TimerExpiry,
    ledger: GrantLedger,
    gateway: GrantGateway,
    *,
    read_current: _ReadTimer,
    clock: Callable[[], datetime],
) -> str:
    """Route one captured event through the common clock, refusal and replay fences."""
    if not isinstance(expiry, TimerExpiry):
        return "blocked"
    try:
        producer = expiry.evidence()
    except (ValueError, OverflowError):
        return "blocked"
    return await coordinate_grants(
        (producer,), ledger, _ExpiryGateway(gateway, read_current, clock), clock=clock
    )


async def recover_expiry(
    expiry: TimerExpiry,
    ticket: Reservation,
    ledger: GrantLedger,
    gateway: GrantGateway,
    verify: Callable[[], Awaitable[tuple[DeliveryProof, ...] | None]],
    *,
    read_current: _ReadTimer,
    clock: Callable[[], datetime],
) -> str:
    """A missing timer or a later renewal cannot prove an earlier delivery."""
    if type(expiry) is not TimerExpiry or type(ticket) is not Reservation:
        return "review"
    try:
        producer = expiry.evidence()
    except (ValueError, OverflowError):
        return "review"
    if ticket.producers != (producer,) or ticket.deltas not in (
        (Delta.REMOVE,),
        (Delta.KEEP,),
    ):
        return "review"
    return await _recover_bound(
        ticket,
        ledger,
        _ExpiryGateway(gateway, read_current, clock),
        verify,
        clock=clock,
    )

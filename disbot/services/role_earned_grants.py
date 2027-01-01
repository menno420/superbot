"""Dormant Q-0293 intake for a newly earned XP or tenure tier.

One sealed event per earned threshold in an enrollment. Live readers must
retain that event through settlement and check the same source under the
ledger lock. A retry is never a new earning. There is no removal or migration
path here. Recalculation requires an independent staff instruction.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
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
class EarnedCrossing:
    """A committed change in XP levels or completed days since the exact join."""

    event: UUID
    target: Target
    enrollment: UUID
    revision: int
    kind: Kind
    chain_id: int
    threshold_id: int
    threshold: int
    previous: int
    current: int
    config_revision: int
    actor_id: int

    def evidence(self) -> Evidence:
        """Keep chain and rule identities stable across role and threshold edits."""
        identifiers = (
            self.chain_id,
            self.threshold_id,
            self.config_revision,
            self.actor_id,
        )
        if (
            self.kind not in (Kind.XP, Kind.TENURE)
            or not isinstance(self.event, UUID)
            or not self.event.int
            or any(type(n) is not int or not 0 < n < 2**63 for n in identifiers)
        ):
            raise ValueError("Invalid earned role identity.")
        source = Source(self.kind, f"{self.chain_id}:{self.threshold_id}")
        intent = Intent(
            self.target, self.enrollment, self.revision, Action.GRANT, source
        )
        return Evidence(
            self.event, intent, self.config_revision, Authority.SYSTEM, self.actor_id
        )

    def crossed(self) -> bool:
        """An existing qualification, correction or repeated level is insufficient."""
        values = (self.previous, self.threshold, self.current)
        return (
            all(type(n) is int for n in values)
            and 0 <= self.previous < self.threshold <= self.current < 2**63
        )


@dataclass(frozen=True)
class EarnedRead:
    """Independent source attestation. Missing evidence never implies consent."""

    crossing: EarnedCrossing
    committed: bool
    first_crossing: bool
    correction: bool
    exempt: bool


_ReadEarned = Callable[[UUID], Awaitable[EarnedRead | None]]


@dataclass(frozen=True)
class _EarnedGateway(RecheckingGateway):
    crossing: EarnedCrossing
    gateway: GrantGateway
    read_current: _ReadEarned

    async def observe(self, original: Evidence) -> Observation | None:
        """Validate both copies. Python equality alone can accept True for 1."""
        if not self.crossing.crossed():
            return None
        live = await self.read_current(original.event)
        if (
            not isinstance(live, EarnedRead)
            or live.committed is not True
            or live.first_crossing is not True
            or live.correction is not False
            or live.exempt is not False
            or not isinstance(live.crossing, EarnedCrossing)
            or not live.crossing.crossed()
            or live.crossing != self.crossing
        ):
            return None
        try:
            if live.crossing.evidence() != original:
                return None
        except (ValueError, OverflowError):
            return None
        return await self.gateway.observe(original)

    async def apply(
        self, original: Evidence, delta: Delta, *, pending: PendingCheck | None = None
    ) -> bool:
        """Recheck after the last pending-receipt wait. Never demote here."""
        if delta is not Delta.ADD:
            return False
        current = await self.observe(original)
        if (
            current is None
            or current.held is not False
            or preflight(
                original,
                current.evidence,
                authorized=current.authorized,
                held=current.held,
                now=datetime.now(tz=timezone.utc),
            )
            is None
        ):
            return False
        return await dispatch_once(self.gateway, original, delta, pending)


async def grant_earned(
    crossing: EarnedCrossing,
    ledger: GrantLedger,
    gateway: GrantGateway,
    *,
    read_current: _ReadEarned,
) -> str:
    """Submit one threshold even when another source already holds the role.

    The reader must independently establish the committed before/after pair,
    first qualification in this enrollment, current eligibility, configuration
    and exemptions. A role list or a periodic scan cannot supply this proof.
    """
    if not isinstance(crossing, EarnedCrossing):
        return "blocked"
    try:
        producer = crossing.evidence()
    except (ValueError, OverflowError):
        return "blocked"
    return await coordinate_grants(
        (producer,), ledger, _EarnedGateway(crossing, gateway, read_current)
    )


async def recover_earned(
    crossing: EarnedCrossing,
    ticket: Reservation,
    ledger: GrantLedger,
    gateway: GrantGateway,
    verify: Callable[[], Awaitable[tuple[DeliveryProof, ...] | None]],
    *,
    read_current: _ReadEarned,
) -> str:
    """Recover one attested add using the sealed crossing, never today's level.

    A Discord ADD requires an independent receipt. KEEP needs no write. Revalidate
    the original progression, enrollment, rule and current exemptions before
    settlement. This path never tries to grant, demote or undo a role.
    """
    if type(crossing) is not EarnedCrossing or not crossing.crossed():
        return "review"
    try:
        producer = crossing.evidence()
    except (ValueError, OverflowError):
        return "review"
    if (
        type(ticket) is not Reservation
        or ticket.producers != (producer,)
        or ticket.deltas not in ((Delta.ADD,), (Delta.KEEP,))
    ):
        return "review"
    return await _recover_bound(
        ticket, ledger, _EarnedGateway(crossing, gateway, read_current), verify
    )

"""Recover pending coordinated role changes from independent delivery receipts.

Dormant until a trusted receipt reader and the live ledger are approved together.
No Discord operation is retried or reversed. An ambiguous batch stays pending.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime

from services.role_grant_policy import Action, Delta, Evidence, Kind, _valid_evidence
from services.role_grants_service import (
    GrantGateway,
    GrantLedger,
    Reservation,
    _manifest,
    _observe_batch,
    _utcnow,
)
from utils.member_turns import one_at_a_time


@dataclass(frozen=True)
class DeliveryProof:
    """One successful operation attested by the independent receipt reader."""

    producer: Evidence
    delta: Delta


_Reader = Callable[[], Awaitable[tuple[DeliveryProof, ...] | None]]


def _recoverable(ticket: Reservation) -> bool:
    if (
        type(ticket) is not Reservation
        or type(ticket.producers) is not tuple
        or type(ticket.deltas) is not tuple
        or len(ticket.producers) != len(ticket.deltas)
        or not 1 <= len(ticket.producers) <= 25
    ):
        return False
    ledger_only = all(change is Delta.KEEP for change in ticket.deltas)
    for producer, change in zip(ticket.producers, ticket.deltas, strict=True):
        if type(producer) is not Evidence or not _valid_evidence(producer):
            return False
        # Only the source-bound adapters below can prove an all-KEEP
        # reservation which required no Discord write. Mixed batches stay held.
        if ledger_only:
            kind = producer.intent.source.kind
            if (
                kind is Kind.TIMER
                and len(ticket.producers) == 1
                and producer.intent.action is Action.RELEASE
                and producer.intent.deadline is not None
            ):
                continue
            if kind is Kind.MENU and producer.intent.action in (
                Action.GRANT,
                Action.RELEASE,
            ):
                continue
            if (
                kind in (Kind.XP, Kind.TENURE)
                and producer.intent.action is Action.GRANT
            ):
                continue
            return False
        adding = producer.intent.action in (Action.GRANT, Action.RESTORE)
        if change is not (Delta.ADD if adding else Delta.REMOVE):
            return False
    try:
        request = _manifest(ticket.producers)
    except ValueError:
        return False
    return request.intents == tuple(p.intent for p in ticket.producers)


def _attested(ticket: Reservation, proofs: tuple[DeliveryProof, ...] | None) -> bool:
    if type(proofs) is not tuple or len(proofs) != len(ticket.producers):
        return False
    return all(
        type(proof) is DeliveryProof
        and type(proof.producer) is Evidence
        and _valid_evidence(proof.producer)
        and proof.producer == producer
        and proof.delta is change
        for proof, producer, change in zip(
            proofs, ticket.producers, ticket.deltas, strict=True
        )
    )


async def _recover_bound(
    ticket: Reservation,
    ledger: GrantLedger,
    gateway: GrantGateway,
    verify: _Reader,
    *,
    clock: Callable[[], datetime] = _utcnow,
) -> str:
    """Only trusted source adapters may attest a complete producer scope."""
    if not _recoverable(ticket):
        return "review"
    target = ticket.producers[0].intent.target
    return await _recover(
        target.guild_id, target.member_id, ticket, ledger, gateway, verify, clock
    )


@one_at_a_time
async def _recover(
    guild_id: int,
    user_id: int,
    ticket: Reservation,
    ledger: GrantLedger,
    gateway: GrantGateway,
    verify: _Reader,
    clock: Callable[[], datetime],
) -> str:
    target = ticket.producers[0].intent.target
    if (guild_id, user_id) != (target.guild_id, target.member_id):
        return "review"
    if await ledger.pending(ticket) is not True:
        return "review"
    if all(delta is Delta.KEEP for delta in ticket.deltas):
        # The locked plan is the authority for a no-write reservation.
        # Role presence alone cannot authorize settlement.
        expected = (True,) * len(ticket.deltas)
    else:
        if not _attested(ticket, await verify()):
            return "review"
        expected = tuple(delta is Delta.ADD for delta in ticket.deltas)
    if await _observe_batch(ticket.producers, gateway, clock) != expected:
        return "review"
    # confirm checks every pending receipt again under the membership lock.
    return "confirmed" if await ledger.confirm(ticket) is True else "review"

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
    for producer, change in zip(ticket.producers, ticket.deltas, strict=True):
        if type(producer) is not Evidence or not _valid_evidence(producer):
            return False
        # KEEP has no independent Discord receipt. Never infer one.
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


async def recover_grants(
    ticket: Reservation,
    ledger: GrantLedger,
    gateway: GrantGateway,
    verify: _Reader,
    *,
    clock: Callable[[], datetime] = _utcnow,
) -> str:
    """Confirm only a fully witnessed pending batch, never dispatch or reserve.

    Bind the gateway and ledger to the same complete producer checks as
    intake, including unchanged menu options and the exact timer schedule.
    Never pass a generic Discord role reader as the recovery gateway.
    Bind verify to independent receipts for this event in ascending role ID
    order. It must not synthesize evidence from the ticket or current roles.
    A reader without positive proof returns None. Cancellation and adapter
    errors propagate, including ambiguous commit acknowledgements.
    """
    if not _recoverable(ticket) or any(
        p.intent.source.kind in (Kind.MENU, Kind.TIMER) for p in ticket.producers
    ):
        return "review"
    return await _recover_bound(ticket, ledger, gateway, verify, clock=clock)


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
    if not _attested(ticket, await verify()):
        return "review"
    expected = tuple(delta is Delta.ADD for delta in ticket.deltas)
    if await _observe_batch(ticket.producers, gateway, clock) != expected:
        return "review"
    # confirm checks every pending receipt again under the membership lock.
    return "confirmed" if await ledger.confirm(ticket) is True else "review"

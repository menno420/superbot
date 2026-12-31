"""An interrupted role change is never replayed to infer delivery."""

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

from services.role_grant_policy import (
    HOLDER, STAFF, Action, Delta, Evidence, Intent, Kind, Source, Target,
)
from services.role_grant_recovery import DeliveryProof, recover_grants
from services.role_grants_service import Observation, Reservation

JOIN = datetime(2026, 12, 31, tzinfo=timezone.utc)
TARGET = Target(10, 20, JOIN, 30)
SOURCE = Source(Kind.MENU, "17")
OLD = Evidence(
    UUID(int=1), Intent(TARGET, UUID(int=2), 3, Action.RELEASE, SOURCE, True),
    1, HOLDER, 20,
)
NEW = replace(OLD, intent=Intent(
    replace(TARGET, role_id=31), UUID(int=2), 0, Action.GRANT, SOURCE
))
TICKET = Reservation((OLD, NEW), (Delta.REMOVE, Delta.ADD))
PROOFS = (DeliveryProof(OLD, Delta.REMOVE), DeliveryProof(NEW, Delta.ADD))


@pytest.fixture
def world():
    gateway = SimpleNamespace(
        observe=AsyncMock(side_effect=lambda p: Observation(p, True, p == NEW)),
        apply=AsyncMock(),
    )
    ledger = SimpleNamespace(
        pending=AsyncMock(return_value=True), confirm=AsyncMock(return_value=True),
        reserve=AsyncMock(),
    )
    yield ledger, gateway, AsyncMock(return_value=PROOFS)
    ledger.reserve.assert_not_awaited()
    gateway.apply.assert_not_awaited()


@pytest.mark.parametrize("proofs", [
    None, True, TICKET, (), PROOFS[:1], PROOFS[::-1], PROOFS * 2, PROOFS[:1] * 2,
    (PROOFS[0], replace(PROOFS[1], delta=Delta.REMOVE)),
])
async def test_partial_or_uncorrelated_delivery_cannot_confirm(world, proofs):
    ledger, gateway, verify = world
    verify.return_value = proofs
    assert await recover_grants(TICKET, ledger, gateway, verify) == "review"
    ledger.confirm.assert_not_awaited()


@pytest.mark.parametrize("changed", [
    replace(NEW, event=UUID(int=3)),
    replace(NEW, actor_id=21),
    replace(NEW, authority=STAFF),
    replace(NEW, config_revision=2),
    replace(NEW, config_revision=True),
    replace(NEW, intent=replace(NEW.intent, enrollment=UUID(int=4))),
    replace(NEW, intent=replace(NEW.intent, source=Source(Kind.MENU, "18"))),
    replace(NEW, intent=replace(NEW.intent, expected_revision=1)),
    replace(NEW, intent=replace(NEW.intent, target=replace(NEW.intent.target, role_id=32))),
    replace(NEW, intent=replace(NEW.intent, target=replace(
        NEW.intent.target, joined_at=JOIN + timedelta(microseconds=1)))),
])
async def test_one_substitution_refuses_the_whole_batch(world, changed):
    ledger, gateway, verify = world
    verify.return_value = (PROOFS[0], DeliveryProof(changed, Delta.ADD))
    assert await recover_grants(TICKET, ledger, gateway, verify) == "review"
    ledger.confirm.assert_not_awaited()


@pytest.mark.parametrize("ticket", [
    Reservation((), ()),
    Reservation((OLD, OLD), (Delta.REMOVE, Delta.REMOVE)),
    Reservation((OLD, NEW), (Delta.REMOVE,)),
    Reservation((OLD, NEW), (Delta.REMOVE, Delta.KEEP)),
    Reservation((OLD, NEW), (Delta.ADD, Delta.REMOVE)),
    Reservation(TICKET.producers[::-1], TICKET.deltas[::-1]),
    Reservation((OLD, replace(NEW, config_revision=2)), TICKET.deltas),
])
async def test_unrecoverable_ticket_skips_external_reads(world, ticket):
    ledger, gateway, verify = world
    assert await recover_grants(ticket, ledger, gateway, verify) == "review"
    ledger.pending.assert_not_awaited()
    ledger.confirm.assert_not_awaited()
    verify.assert_not_awaited()
    gateway.observe.assert_not_awaited()


@pytest.mark.parametrize("reading", [
    None, Observation(NEW, False, True), Observation(NEW, 1, True),
    Observation(NEW, True, 1), Observation(NEW, True, False),
    Observation(replace(NEW, config_revision=8), True, True),
])
async def test_live_checks_follow_proof_without_reissuing(world, reading):
    ledger, gateway, verify = world
    gateway.observe.side_effect = [Observation(OLD, True, False), reading]
    assert await recover_grants(TICKET, ledger, gateway, verify) == "review"
    ledger.confirm.assert_not_awaited()


async def test_cancelled_and_racing_recovery(world):
    ledger, gateway, verify = world
    verify.side_effect = asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError):
        await recover_grants(TICKET, ledger, gateway, verify)
    ledger.confirm.assert_not_awaited()

    verify.side_effect = None
    ledger.pending.side_effect = [True, False]
    results = await asyncio.gather(*(recover_grants(TICKET, ledger, gateway, verify) for _ in range(2)))
    assert sorted(results) == ["confirmed", "review"]
    ledger.confirm.assert_awaited_once_with(TICKET)


async def test_changed_ledger_at_confirmation_is_not_success(world):
    ledger, gateway, verify = world
    ledger.confirm.return_value = False
    assert await recover_grants(TICKET, ledger, gateway, verify) == "review"
    ledger.confirm.assert_awaited_once_with(TICKET)

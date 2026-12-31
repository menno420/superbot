"""Synthetic committed progress, source receipts and external observations."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

from services.role_earned_grants import EarnedCrossing, EarnedRead, grant_earned
from services.role_grant_policy import (
    Action,
    Authority,
    Delta,
    Kind,
    Refusal,
    Snapshot,
    Source,
    Target,
    plan,
)
from services.role_grants_service import Observation, Reservation

JOIN = datetime(2026, 12, 31, tzinfo=timezone.utc)
TARGET = Target(10, 20, JOIN, 30)
EVENT = EarnedCrossing(
    UUID(int=1),
    TARGET,
    UUID(int=2),
    7,
    Kind.XP,
    1,
    23,
    5,
    4,
    6,
    3,
    42,
)


def _ports(event=EVENT, *, sources=frozenset(), held=False, revoked=False):
    ledger, remote = AsyncMock(), AsyncMock()
    read = AsyncMock(return_value=EarnedRead(event, True, True, False, False))
    state = Snapshot(event.target, event.revision, sources, revoked=revoked)

    async def reserve(batch, observed, now):
        assert batch == (event.evidence(),)
        if observed is None:
            return "blocked"
        intent = batch[0].intent
        decision = plan(
            state,
            target=intent.target,
            expected_revision=intent.expected_revision,
            held=observed[0],
            action=intent.action,
            source=intent.source,
        )
        if isinstance(decision, Refusal):
            return decision.value
        return Reservation(batch, (decision.discord,))

    async def observe(item):
        return Observation(item, True, held or bool(remote.apply.await_count))

    ledger.reserve.side_effect = reserve
    ledger.pending.return_value = ledger.confirm.return_value = True
    remote.observe.side_effect = observe
    remote.apply.return_value = True
    return ledger, remote, read


@pytest.mark.parametrize("kind", [Kind.XP, Kind.TENURE])
@pytest.mark.parametrize(
    "other", [None, Kind.MENU, Kind.TIMER, Kind.STAFF, Kind.XP, Kind.TENURE]
)
async def test_exact_crossing_preserves_parallel_access_and_does_not_dispatch_twice(
    kind, other
):
    event = replace(EVENT, kind=kind)
    item = event.evidence()
    assert item.authority is Authority.SYSTEM
    assert item.intent.source == Source(kind, "1:23")
    assert item.intent.action is Action.GRANT
    sources = frozenset({Source(other, "12:3")}) if other else frozenset()
    ledger, remote, read = _ports(event, sources=sources, held=bool(other))
    assert await grant_earned(event, ledger, remote, read_current=read) == "confirmed"
    read.assert_awaited_with(event.event)
    delta = Delta.KEEP if other else Delta.ADD
    ledger.confirm.assert_awaited_once_with(Reservation((item,), (delta,)))
    ledger.reserve.side_effect = None
    ledger.reserve.return_value = "confirmed"
    assert await grant_earned(event, ledger, remote, read_current=read) == "confirmed"
    if other:
        remote.apply.assert_not_awaited()
    else:
        remote.apply.assert_awaited_once_with(item, Delta.ADD)


@pytest.mark.parametrize(
    "fields",
    [
        dict(previous=5),
        dict(previous=6),
        dict(previous=-1),
        dict(current=4),
        dict(previous=False),
        dict(current=6.0),
        dict(threshold=True),
    ],
)
async def test_historical_and_invalid_progress_burns_intake(fields):
    event = replace(EVENT, **fields)
    ledger, remote, read = _ports(event)
    assert await grant_earned(event, ledger, remote, read_current=read) == "blocked"
    assert ledger.reserve.await_args.args[1] is None
    remote.apply.assert_not_awaited()
    ledger.confirm.assert_not_awaited()


@pytest.mark.parametrize(
    "fields",
    [
        dict(kind=Kind.MENU),
        dict(enrollment=None),
        dict(chain_id=True),
        dict(threshold_id=0),
        dict(revision=True),
        dict(actor_id=0),
        dict(config_revision=None),
        dict(event=None),
    ],
)
async def test_invalid_identity_is_not_an_authenticated_request(fields):
    ledger, remote, read = _ports()
    assert (
        await grant_earned(replace(EVENT, **fields), ledger, remote, read_current=read)
        == "blocked"
    )
    ledger.reserve.assert_not_awaited()
    remote.apply.assert_not_awaited()


@pytest.mark.parametrize(
    "fields",
    [
        dict(event=UUID(int=3)),
        dict(enrollment=UUID(int=4)),
        dict(kind=Kind.TENURE),
        dict(chain_id=2),
        dict(chain_id=True),
        dict(threshold_id=21),
        dict(threshold=6),
        dict(current=7),
        dict(previous=3),
        dict(revision=8),
        dict(config_revision=4),
        dict(actor_id=43),
        dict(target=replace(TARGET, role_id=31)),
        dict(target=replace(TARGET, joined_at=JOIN + timedelta(microseconds=1))),
    ],
)
async def test_independent_witness_must_match_even_if_still_eligible(fields):
    ledger, remote, read = _ports()
    read.return_value = replace(read.return_value, crossing=replace(EVENT, **fields))
    assert await grant_earned(EVENT, ledger, remote, read_current=read) == "blocked"
    remote.apply.assert_not_awaited()


@pytest.mark.parametrize(
    "fields",
    [
        dict(committed=False),
        dict(committed=1),
        dict(first_crossing=False),
        dict(first_crossing=None),
        dict(correction=True),
        dict(correction=0),
        dict(exempt=True),
        dict(exempt=None),
    ],
)
async def test_uncertain_or_ineligible_source_never_becomes_a_grant(fields):
    ledger, remote, read = _ports()
    read.return_value = replace(read.return_value, **fields)
    assert await grant_earned(EVENT, ledger, remote, read_current=read) == "blocked"
    remote.apply.assert_not_awaited()


@pytest.mark.parametrize("revoked", [True, False])
async def test_never_restore_revoked_or_adopt_unknown_access(revoked):
    ledger, remote, read = _ports(revoked=revoked, held=not revoked)
    outcome = await grant_earned(EVENT, ledger, remote, read_current=read)
    assert outcome == ("revoked" if revoked else "review")
    remote.apply.assert_not_awaited()
    ledger.confirm.assert_not_awaited()


@pytest.mark.parametrize(
    "stage", ["exempt", "permission", "rejoin", "lost", "after_add"]
)
async def test_change_during_final_check_never_dispatches_or_blindly_settles(stage):
    ledger, remote, read = _ports()

    async def pending(ticket):
        if ledger.pending.await_count == 2:
            if stage == "exempt":
                read.return_value = replace(read.return_value, exempt=True)
            if stage in ("permission", "rejoin"):
                changed = (
                    replace(EVENT, enrollment=UUID(int=7))
                    if stage == "rejoin"
                    else EVENT
                )
                remote.observe.side_effect = None
                remote.observe.return_value = Observation(
                    changed.evidence(), stage != "permission", False
                )
        return True

    async def dispatch(item, delta):
        if stage == "after_add":
            read.return_value = None
        return stage != "lost"

    ledger.pending.side_effect = pending
    remote.apply.side_effect = dispatch
    assert await grant_earned(EVENT, ledger, remote, read_current=read) == "review"
    assert remote.apply.await_count == int(stage in {"lost", "after_add"})
    ledger.confirm.assert_not_awaited()

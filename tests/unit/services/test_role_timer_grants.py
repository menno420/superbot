"""Exercise the expiry producer through the actual shared coordinator."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from services.role_grant_policy import Action, Authority, Delta, Kind, Source, Target
from services.role_grants_service import Observation, Reservation
from services.role_timer_grants import TimerExpiry, expire_timer, recover_expiry

JOIN = datetime(2026, 12, 31, tzinfo=timezone.utc)
DUE = JOIN + timedelta(minutes=5)
TICK = timedelta(microseconds=1)
TASK = TimerExpiry(
    uuid4(),
    Target(11, 12, JOIN, 13),
    uuid4(),
    3,
    Source(Kind.TIMER, "abc"),
    DUE,
    2,
    77,
)


def _ports(delta=Delta.REMOVE):
    ledger, remote = AsyncMock(), AsyncMock()
    read = AsyncMock(return_value=TASK)
    expected = TASK.evidence()

    async def reserve(batch, held, now):
        assert batch == (expected,)
        return "blocked" if held is None else Reservation(batch, (delta,))

    async def observe(event):
        return Observation(event, True, not remote.apply.await_count)

    ledger.reserve.side_effect = reserve
    ledger.pending.return_value = ledger.confirm.return_value = True
    remote.observe.side_effect = observe
    remote.apply.return_value = True
    return ledger, remote, read


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [Delta.REMOVE, Delta.KEEP])
async def test_exact_expiry_and_replay_never_dispatch_twice(change):
    ledger, remote, read = _ports(change)
    event = TASK.evidence()
    assert event.authority is Authority.SYSTEM
    assert event.intent.action is Action.RELEASE
    assert event.intent.deadline == DUE
    assert event.intent.enrollment == TASK.enrollment
    assert event.intent.source == TASK.source
    assert (
        await expire_timer(TASK, ledger, remote, read_current=read, clock=lambda: DUE)
        == "confirmed"
    )
    read.assert_awaited_with(TASK.target, TASK.source)
    ledger.confirm.assert_awaited_once()
    read.return_value = None
    assert (
        await expire_timer(TASK, ledger, remote, read_current=read, clock=lambda: DUE)
        == "blocked"
    )
    if change is Delta.REMOVE:
        remote.apply.assert_awaited_once_with(event, Delta.REMOVE)
    else:
        remote.apply.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "current",
    [
        None,
        {"expires_at": DUE},
        replace(TASK, deadline=DUE + TICK),
        replace(TASK, deadline=DUE - TICK),
        replace(TASK, revision=4),
        replace(TASK, enrollment=uuid4()),
        replace(TASK, event=uuid4()),
        replace(TASK, config_revision=3),
        replace(TASK, actor_id=78),
        replace(TASK, target=replace(TASK.target, joined_at=JOIN + TICK)),
        replace(TASK, target=replace(TASK.target, role_id=14)),
        replace(TASK, source=Source(Kind.TIMER, "another")),
    ],
)
async def test_timer_witness_must_match_even_after_both_deadlines(current):
    ledger, remote, read = _ports()
    read.return_value = current
    assert (
        await expire_timer(
            TASK, ledger, remote, read_current=read, clock=lambda: DUE + TICK
        )
        == "blocked"
    )
    ledger.reserve.assert_awaited_once_with((TASK.evidence(),), None, DUE + TICK)
    remote.apply.assert_not_awaited()
    ledger.confirm.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad",
    [
        {"expires_at": DUE},
        replace(TASK, deadline=None),
        replace(TASK, enrollment=None),
        replace(TASK, deadline=DUE.replace(tzinfo=None)),
        replace(TASK, deadline=JOIN),
        replace(TASK, source=Source(Kind.MENU, "abc")),
        replace(TASK, actor_id=True),
    ],
)
async def test_incomplete_timer_cannot_become_a_holder_release(bad):
    ledger, remote, read = _ports()
    assert (
        await expire_timer(bad, ledger, remote, read_current=read, clock=lambda: DUE)
        == "blocked"
    )
    ledger.reserve.assert_not_awaited()
    remote.apply.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["early", "renewed", "lost", "changed_join"])
async def test_timer_stops_at_each_dispatch_boundary(stage):
    ledger, remote, read = _ports()
    now = DUE - TICK if stage == "early" else DUE
    if stage == "renewed":

        async def pending(ticket):
            read.return_value = replace(TASK, revision=4, deadline=DUE + TICK)
            return True

        ledger.pending.side_effect = pending
    if stage == "lost":
        remote.apply.return_value = False
    if stage == "changed_join":
        remote.observe.return_value = Observation(
            replace(TASK, enrollment=uuid4()).evidence(), True, True
        )
        remote.observe.side_effect = None
    status = await expire_timer(
        TASK, ledger, remote, read_current=read, clock=lambda: now
    )
    assert status == ("blocked" if stage in {"early", "changed_join"} else "review")
    assert remote.apply.await_count == int(stage == "lost")
    ledger.confirm.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("damage", ["renewal", "permission", "missing"])
async def test_last_pending_wait_can_invalidate_expiry(damage):
    ledger, remote, read = _ports()

    async def pending(ticket):
        if ledger.pending.await_count == 2:
            if damage == "renewal":
                read.return_value = replace(TASK, revision=4, deadline=DUE + TICK)
            else:
                remote.observe.side_effect = None
                remote.observe.return_value = Observation(
                    TASK.evidence(), damage != "permission", damage != "missing"
                )
        return True

    ledger.pending.side_effect = pending
    assert await expire_timer(TASK, ledger, remote, read_current=read, clock=lambda: DUE) == "review"
    remote.apply.assert_not_awaited()
    ledger.confirm.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["current", "renewed", "early", "absent", "stopped"])
async def test_restart_expiry_preserving_an_independent_grant(state):
    ledger, remote, read = _ports(Delta.KEEP)
    event = TASK.evidence()
    ticket = Reservation((event,), (Delta.KEEP,))
    verify = AsyncMock()
    if state == "renewed":
        read.return_value = replace(TASK, revision=4, deadline=DUE + TICK)
    if state == "absent":
        remote.observe.side_effect = None
        remote.observe.return_value = Observation(event, True, False)
    ledger.pending.return_value = state != "stopped"
    result = await recover_expiry(
        TASK, ticket, ledger, remote, verify,
        read_current=read, clock=lambda: DUE - TICK if state == "early" else DUE,
    )
    assert result == ("confirmed" if state == "current" else "review")
    assert ledger.confirm.await_count == int(state == "current")
    verify.assert_not_awaited()
    remote.apply.assert_not_awaited()

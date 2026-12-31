"""Independent Q-0293 checks of the dormant ledger on disposable PostgreSQL.

Strict xfail marks a reproduced defect. It flips when the defect is fixed.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from uuid import uuid4

import pytest

from services.role_earned_grants import EarnedCrossing, grant_earned, recover_earned
from services.role_earned_intake import capture, load_crossing
from services.role_earned_grants import EarnedRead
from services.role_grant_ledger import EarnedLedger
from services.role_grant_policy import HOLDER, Delta, Kind, Target
from services.role_grant_recovery import DeliveryProof
from services.role_grants_service import Reservation
from tests.unit.db.test_grant_receipts_database import (  # noqa: F401 - fixture
    JOIN,
    MENU,
    ONE,
    _Discord,
    _erase,
    _membership,
    _producer,
    _run,
    database,
    sources,
)


def _crossing(kind=Kind.XP, *, chain=2, threshold_id=33, revision=0):
    return EarnedCrossing(
        uuid4(),
        Target(*ONE[:4]),
        ONE[4],
        revision,
        kind,
        chain,
        threshold_id,
        5,
        4,
        5,
        1,
        77,
    )


async def _capture(db, item):
    async with db.acquire() as conn, conn.transaction():
        return await capture(conn, item, correction=False, exempt=False)


def _ledger(db, item):
    async def eligible(conn, crossing):
        return True

    return EarnedLedger(db, item, eligible)


def _reader(item):
    async def read(event):
        return EarnedRead(item, True, True, False, False)

    return read


async def _dispatch(db, item, remote):
    return await grant_earned(
        item, _ledger(db, item), remote, read_current=_reader(item)
    )


@pytest.mark.xfail(
    strict=True,
    reason="Two thresholds for one role crossed before dispatch: settling the first "
    "bumps the target revision and the second committed crossing is permanently stale.",
)
async def test_second_earned_source_for_same_role_is_recorded(database):
    db, remote = database, _Discord()
    xp = _crossing(Kind.XP)
    tenure = _crossing(Kind.TENURE, chain=3, threshold_id=44)
    assert await _capture(db, xp)
    assert await _capture(db, tenure)
    assert await _dispatch(db, xp, remote) == "confirmed"
    assert await _dispatch(db, tenure, remote) == "confirmed"
    assert await sources(db) == {("xp", "2:33"), ("tenure", "3:44")}


@pytest.mark.xfail(
    strict=True,
    reason="A menu pick settling between the earned commit and its dispatch strands "
    "the earned source; releasing the menu then removes earned access.",
)
async def test_menu_pick_before_earned_dispatch_keeps_earned_access(database):
    db, remote = database, _Discord()
    xp = _crossing()
    assert await _capture(db, xp)
    assert await _run(db, remote, _producer(MENU, 0, HOLDER)) == "confirmed"
    assert await _dispatch(db, xp, remote) == "confirmed"
    release = ("release", "menu", "1")
    assert await _run(db, remote, _producer(release, 2, HOLDER)) == "confirmed"
    assert remote.held == {13}


@pytest.mark.xfail(
    strict=True,
    reason="capture() with a revision read before a concurrent settlement returns "
    "False and consumes the tier as ineligible; a later correct capture is ignored.",
)
async def test_stale_revision_does_not_consume_the_first_crossing(database):
    db, remote = database, _Discord()
    stale = _crossing(revision=0)
    assert await _run(db, remote, _producer(MENU, 0, HOLDER)) == "confirmed"
    assert not await _capture(db, stale)
    assert await _capture(db, replace(stale, revision=1))


@pytest.mark.xfail(
    strict=True,
    reason="Replaying a confirmed earned event answers 'blocked' instead of 'confirmed' "
    "because the sealed crossing is only loadable at its pre-settlement revision.",
)
async def test_confirmed_earned_replay_reports_confirmed(database):
    db, remote = database, _Discord()
    xp = _crossing()
    assert await _capture(db, xp)
    assert await _dispatch(db, xp, remote) == "confirmed"
    async with db.acquire() as conn, conn.transaction():
        assert await load_crossing(conn, xp.event) is None
    assert await _dispatch(db, xp, remote) == "confirmed"


@pytest.mark.xfail(
    strict=True,
    reason="A restart between commit and settlement of a zero-write (KEEP) change has "
    "no recovery path and leaves every role of that member fenced as pending.",
)
async def test_restart_after_keep_reservation_is_recoverable(database):
    db, remote = database, _Discord()
    assert await _run(db, remote, _producer(MENU, 0, HOLDER)) == "confirmed"
    xp = _crossing(revision=1)
    assert await _capture(db, xp)
    ledger = _ledger(db, xp)
    ticket = await ledger.reserve((xp.evidence(),), (True,), JOIN)
    assert isinstance(ticket, Reservation) and ticket.deltas == (Delta.KEEP,)

    async def proof():
        return (DeliveryProof(xp.evidence(), Delta.KEEP),)

    assert (
        await recover_earned(
            xp, ticket, ledger, remote, proof, read_current=_reader(xp)
        )
        == "confirmed"
    )


async def test_competing_workers_get_one_dispatch_permit(database):
    db = database
    xp = _crossing()
    assert await _capture(db, xp)
    results = await asyncio.gather(
        *(_ledger(db, xp).reserve((xp.evidence(),), (False,), JOIN) for _ in range(6))
    )
    assert sum(isinstance(r, Reservation) for r in results) == 1
    assert all(r == "pending" for r in results if not isinstance(r, Reservation))


async def test_old_work_cannot_cross_a_same_join_reenrollment(database):
    db, remote = database, _Discord()
    xp = _crossing()
    assert await _capture(db, xp)
    ledger = _ledger(db, xp)
    ticket = await ledger.reserve((xp.evidence(),), (False,), JOIN)
    assert isinstance(ticket, Reservation)
    queued = _producer(MENU, 0, HOLDER)
    assert await _erase(db, _membership(ONE))
    await db.execute("INSERT INTO grant_member VALUES ($1,$2,$3,$4)", *ONE[:3], uuid4())
    await db.execute(
        "INSERT INTO grant_target (guild_id,member_id,joined_at,role_id) VALUES ($1,$2,$3,$4)",
        *ONE[:4],
    )
    assert not await ledger.pending(ticket)
    assert not await ledger.confirm(ticket)
    assert await _run(db, remote, queued) == "missing"
    assert not remote.sent and not await sources(db)

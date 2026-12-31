"""Independent check: one uncertain delivery must not veto staff revocation.

Uses the disposable Q-0293 fixture and real PostgreSQL. No startup schema.
"""

from __future__ import annotations

import pytest

from services.role_grant_policy import HOLDER, STAFF, SYSTEM
from tests.unit.db.test_grant_receipts_database import (  # noqa: F401
    DUE,
    MENU,
    REVOKE,
    TIMER,
    _Discord,
    _producer,
    _run,
    database,
    sources,
)


async def _lost_reply():
    return False


async def test_control_revocation_works_when_nothing_is_pending(database):
    remote = _Discord()
    assert await _run(database, remote, _producer(MENU, 0, HOLDER)) == "confirmed"
    assert await _run(database, remote, _producer(REVOKE, 1, STAFF)) == "confirmed"
    assert not remote.held


@pytest.mark.xfail(
    strict=True,
    reason="a pending receipt makes revocation 'busy' and permanently burns its event",
)
async def test_staff_revocation_is_recorded_while_a_grant_is_uncertain(database):
    db, remote = database, _Discord()
    remote.fault = _lost_reply  # Discord applied it, the reply was lost.
    assert await _run(db, remote, _producer(MENU, 0, HOLDER)) == "review"
    remote.fault = None
    revoke = _producer(REVOKE, 0, STAFF)
    outcome = await _run(db, remote, revoke)  # today: "busy"
    retry = await _run(db, remote, revoke)  # today: "sealed"
    revoked = await db.fetchval(
        "SELECT revoked FROM grant_target WHERE guild_id=11 AND role_id=13"
    )
    assert revoked and not remote.held, (outcome, retry, revoked, remote.held)


@pytest.mark.xfail(
    strict=True,
    reason="quarantine is member-wide: an unrelated lost reply stops timer expiry",
)
async def test_timer_still_expires_when_another_role_is_uncertain(database):
    db, remote = database, _Discord()
    assert await _run(db, remote, _producer(TIMER, 0, STAFF)) == "confirmed"
    await db.execute(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           SELECT guild_id, member_id, joined_at, 14 FROM grant_target
           WHERE guild_id=11 AND role_id=13"""
    )
    from tests.unit.db.test_grant_receipts_database import ONE

    other = (*ONE[:3], 14, ONE[4])
    remote.fault = _lost_reply
    assert await _run(db, remote, _producer(MENU, 0, HOLDER, target=other)) == "review"
    remote.fault = None
    expire = _producer(("expire", "timer", "1", DUE), 1, SYSTEM)
    assert await _run(db, remote, expire, at=DUE) == "confirmed"

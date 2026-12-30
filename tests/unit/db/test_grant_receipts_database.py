"""Disposable PostgreSQL contract, deliberately outside the startup migration chain.

The tiny writers below model persistence only. An authorized service must first
plan a legal change and later reconcile Discord before choosing confirm or abort.
"""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

JOIN = datetime(2026, 12, 30, tzinfo=timezone.utc)
ONE = (11, 12, JOIN, 13)
OTHER = (21, 12, JOIN, 13)
MENU = ("add", "menu", "1")
XP = ("add", "xp", "1")
TIMER = ("add", "timer", "1")
END = ("release", "timer", "1")
REVOKE = ("revoke", "staff", "1")
RESTORE = ("restore", "staff", "1")
DDL = Path(__file__).with_name("fixtures") / "grant_receipts.sql"


@pytest_asyncio.fixture
async def database():
    if os.environ.get("REQUIRE_POSTGRES") != "1":
        pytest.skip("Disposable PostgreSQL required")
    url = os.environ["DATABASE_URL"]
    # A fresh schema isolates both connections from all existing objects.
    schema = "grant_test_" + uuid4().hex
    async def isolate(conn):
        await conn.execute(f'SET search_path TO "{schema}"')

    async with asyncpg.create_pool(url, min_size=1, max_size=3, setup=isolate) as db:
        await db.execute(f'CREATE SCHEMA "{schema}"')
        try:
            await db.execute(DDL.read_text(encoding="utf-8"))
            await db.executemany(
                """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
                   VALUES ($1,$2,$3,$4)""", [ONE, OTHER]
            )
            yield db
        finally:
            await db.execute(f'DROP SCHEMA "{schema}" CASCADE')


async def _lock(conn, target):
    return await conn.fetchrow(
        """SELECT target_id, revision, revoked FROM grant_target
           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND role_id=$4
           FOR UPDATE""", *target
    )


async def _reserve(conn, target, request, revision, change):
    """Call inside a short transaction. Only 'reserved' permits new dispatch."""
    row = await _lock(conn, target)
    if row is None:
        return "missing"
    key = row["target_id"]
    receipt = await conn.fetchrow(
        """SELECT status, expected_revision, action, kind, source_key
           FROM grant_operation WHERE target_id=$1 AND request_id=$2""", key, request
    )
    if receipt is not None:
        if tuple(receipt)[1:] != (revision, *change):
            return "mismatch"
        return receipt["status"]
    if row["revision"] != revision:
        return "blocked"
    if change[0] in ("revoke", "restore") and change[1] != "staff":
        return "blocked"
    if row["revoked"] and change[0] not in ("restore", "revoke"):
        return "blocked"
    inserted = await conn.fetchval(
        """INSERT INTO grant_operation
           (target_id, request_id, expected_revision, action, kind, source_key)
           VALUES ($1,$2,$3,$4,$5,$6) ON CONFLICT DO NOTHING RETURNING true""",
        key, request, revision, *change
    )
    return "reserved" if inserted else "busy"


async def reserve(db, target, request, revision, change):
    async with db.acquire() as conn, conn.transaction():
        return await _reserve(conn, target, request, revision, change)


async def finish(conn, target, request, confirmed):
    """Require the caller's transaction. No dispatch or retries here."""
    row = await _lock(conn, target)
    if row is None:
        return "missing"
    key = row["target_id"]
    status = "confirmed" if confirmed else "aborted"
    operation = await conn.fetchrow(
        """UPDATE grant_operation SET status=$4
           WHERE target_id=$1 AND request_id=$2 AND expected_revision=$3
           AND status='pending' RETURNING action, kind, source_key""",
        key, request, row["revision"], status
    )
    if operation is None:
        return "unchanged"
    action, kind, source = operation
    if confirmed:
        if action in ("add", "restore"):
            await conn.execute(
                "INSERT INTO grant_source VALUES ($1,$2,$3) ON CONFLICT DO NOTHING",
                key, kind, source
            )
        elif action == "release":
            await conn.execute(
                "DELETE FROM grant_source WHERE target_id=$1 AND kind=$2 AND source_key=$3",
                key, kind, source
            )
        else:
            await conn.execute("DELETE FROM grant_source WHERE target_id=$1", key)
    await conn.execute(
        """UPDATE grant_target SET revision=revision+1, revoked=$2
           WHERE target_id=$1""", key, action == "revoke" if confirmed else row["revoked"]
    )
    return status


async def complete(db, request, confirmed=True, target=ONE):
    async with db.acquire() as conn, conn.transaction():
        return await finish(conn, target, request, confirmed)


async def sources(db, target=ONE):
    rows = await db.fetch(
        """SELECT kind, source_key FROM grant_source JOIN grant_target USING(target_id)
           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND role_id=$4""", *target
    )
    return {tuple(row) for row in rows}


async def test_two_workers_and_ambiguous_acknowledgement(database):
    db = database
    a, b = uuid4(), uuid4()
    async with db.acquire() as left, db.acquire() as right:
        assert left.get_server_pid() != right.get_server_pid()
        async def worker(conn, request):
            async with conn.transaction():
                return await _reserve(conn, ONE, request, 0, MENU)

        results = await asyncio.gather(worker(left, a), worker(right, b))
    assert sorted(results) == ["busy", "reserved"]
    winner, loser = (a, b) if results[0] == "reserved" else (b, a)
    assert await reserve(db, ONE, winner, 0, MENU) == "pending"
    assert await reserve(db, ONE, winner, 0, XP) == "mismatch"
    assert await complete(db, loser) == "unchanged"
    assert await complete(db, winner, target=OTHER) == "unchanged"
    assert await complete(db, winner) == "confirmed"
    assert await complete(db, winner, False) == "unchanged"
    assert await reserve(db, ONE, winner, 0, MENU) == "confirmed"
    assert await reserve(db, ONE, loser, 0, XP) == "blocked"
    assert await sources(db) == {("menu", "1")}
    assert not await sources(db, OTHER)


async def test_interruption_rolls_back_completion_but_keeps_reservation(database):
    db = database
    request = uuid4()
    assert await reserve(db, ONE, request, 0, TIMER) == "reserved"
    with pytest.raises(asyncio.CancelledError):
        async with db.acquire() as conn, conn.transaction():
            assert await finish(conn, ONE, request, True) == "confirmed"
            raise asyncio.CancelledError
    assert not await sources(db)
    assert await reserve(db, ONE, request, 0, TIMER) == "pending"
    assert await complete(db, request, False) == "aborted"
    assert await reserve(db, ONE, request, 0, TIMER) == "aborted"
    assert await complete(db, request) == "unchanged"
    assert await reserve(db, ONE, uuid4(), 0, MENU) == "blocked"
    assert await reserve(db, ONE, uuid4(), 1, MENU) == "reserved"


async def test_timer_expiry_keeps_earned_access_and_revocation_fences_replay(database):
    db = database
    for revision, change in enumerate([TIMER, XP, END, REVOKE]):
        request = uuid4()
        assert await reserve(db, ONE, request, revision, change) == "reserved"
        assert await complete(db, request) == "confirmed"
        if change == END:
            assert await sources(db) == {("xp", "1")}
    assert not await sources(db)
    assert await reserve(db, ONE, uuid4(), 4, XP) == "blocked"


async def test_erasure_cascades_and_late_work_cannot_touch_rejoined_member(database):
    db = database
    request = uuid4()
    for target in (ONE, OTHER):
        assert await reserve(db, target, request, 0, XP) == "reserved"
        assert await complete(db, request, target=target) == "confirmed"
    pending = uuid4()
    assert await reserve(db, ONE, pending, 1, MENU) == "reserved"
    await db.execute("DELETE FROM grant_target WHERE guild_id=$1 AND member_id=$2", 11, 12)
    assert await db.fetchval("SELECT count(*) FROM grant_operation") == 1
    assert await db.fetchval("SELECT count(*) FROM grant_source") == 1
    assert await reserve(db, ONE, pending, 1, MENU) == "missing"
    new = (11, 12, JOIN + timedelta(microseconds=1), 13)
    await db.execute(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           VALUES ($1,$2,$3,$4)""", *new
    )
    assert await complete(db, pending) == "missing"
    assert await complete(db, pending, target=new) == "unchanged"
    assert not await sources(db, new)
    assert await sources(db, OTHER) == {("xp", "1")}


async def test_batch_refusal_rolls_back_first_reservation(database):
    db = database
    second = (11, 12, JOIN, 14)
    await db.execute(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           VALUES ($1,$2,$3,$4)""", *second
    )
    assert await reserve(db, second, uuid4(), 0, TIMER) == "reserved"
    batch = uuid4()
    with pytest.raises(RuntimeError, match="busy"):
        async with db.acquire() as conn, conn.transaction():
            assert await _reserve(conn, ONE, batch, 0, MENU) == "reserved"
            result = await _reserve(conn, second, batch, 0, MENU)
            if result != "reserved":
                raise RuntimeError(result)
    assert await reserve(db, ONE, batch, 0, MENU) == "reserved"


async def test_two_reactions_on_one_message_are_independent(database):
    db = database
    one = "777:⚓"
    two = "777:🛟"
    for revision, change in enumerate([
        ("add", "reaction", one),
        ("add", "reaction", two),
        ("release", "reaction", one),
    ]):
        request = uuid4()
        assert await reserve(db, ONE, request, revision, change) == "reserved"
        assert await complete(db, request) == "confirmed"
        if revision == 1:
            assert await sources(db) == {("reaction", one), ("reaction", two)}
    assert await sources(db) == {("reaction", two)}


async def test_failed_staff_restore_preserves_the_revocation_fence(database):
    db = database
    revoked, failed, restored = uuid4(), uuid4(), uuid4()
    assert await reserve(db, ONE, revoked, 0, REVOKE) == "reserved"
    assert await complete(db, revoked) == "confirmed"
    assert await reserve(db, ONE, uuid4(), 1, ("restore", "menu", "1")) == "blocked"
    assert await reserve(db, ONE, failed, 1, RESTORE) == "reserved"
    assert await complete(db, failed, False) == "aborted"
    assert not await sources(db)
    assert await reserve(db, ONE, uuid4(), 2, XP) == "blocked"
    assert await complete(db, failed) == "unchanged"
    assert await reserve(db, ONE, restored, 2, RESTORE) == "reserved"
    assert await complete(db, restored) == "confirmed"
    assert await sources(db) == {("staff", "1")}
    assert await complete(db, revoked) == "unchanged"
    assert await reserve(db, ONE, uuid4(), 3, XP) == "reserved"


@pytest.mark.parametrize("kind", ["xp", "tenure"])
async def test_earned_release_needs_explicit_recalculation(database, kind):
    db = database
    grant = uuid4()
    assert await reserve(db, ONE, grant, 0, ("add", kind, "1")) == "reserved"
    assert await complete(db, grant) == "confirmed"
    assert await reserve(db, ONE, uuid4(), 1, ("release", kind, "1")) == "blocked"
    assert await sources(db) == {(kind, "1")}

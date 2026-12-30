"""Disposable PostgreSQL contract, deliberately outside the startup migration chain.

The tiny writers below exercise policy under a target lock. The caller still owns
authorization, fresh Discord evidence and reconciliation before confirmation.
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

from services.role_grant_policy import (
    Action,
    Delta,
    Kind,
    Refusal,
    Snapshot,
    Source,
    Target,
    plan,
)

JOIN = datetime(2026, 12, 30, tzinfo=timezone.utc)
ONE = (11, 12, JOIN, 13)
OTHER = (21, 12, JOIN, 13)
MENU = ("add", "menu", "1")
XP = ("add", "xp", "1")
DUE = JOIN + timedelta(hours=1)
TIMER = ("add", "timer", "1", DUE)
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


async def _reserve(conn, target, request, revision, change, *, held, exclusive=False):
    """Call inside a short transaction. Inspect discord_delta only on a fresh reservation."""
    row = await _lock(conn, target)
    if row is None:
        return "missing"
    key = row["target_id"]
    action, kind, source_key, *times = change
    if len(times) > 1:
        return "blocked"
    deadline = times[0] if times else None
    if (kind == "timer" and action in ("add", "expire")) != (deadline is not None):
        return "blocked"
    receipt = await conn.fetchrow(
        """SELECT status, expected_revision, action, kind, source_key, exclusive_exit, deadline
           FROM grant_operation WHERE target_id=$1 AND request_id=$2""", key, request
    )
    if receipt is not None:
        if tuple(receipt)[1:] != (revision, action, kind, source_key, exclusive, deadline):
            return "mismatch"
        return receipt["status"]
    if await conn.fetchval(
        "SELECT EXISTS(SELECT FROM grant_operation WHERE target_id=$1 AND status='pending')",
        key,
    ):
        return "busy"
    if action not in {"add", "expire", "release", "recalculate", "revoke", "restore"}:
        return "blocked"
    if action == "revoke" and kind != "staff":
        return "blocked"
    renewing = False
    if action == "expire" or deadline is not None:
        if kind != "timer" or deadline is None:
            return "blocked"
        active = await conn.fetchval(
            """SELECT expires_at FROM grant_source
               WHERE target_id=$1 AND kind='timer' AND source_key=$2""", key, source_key
        )
        if action == "expire" and (active is None or active > deadline):
            return "blocked"
        if action == "add" and active is not None:
            if active > deadline:
                return "blocked"
            renewing = active < deadline
    current = await conn.fetch("SELECT kind, source_key FROM grant_source WHERE target_id=$1", key)
    before = frozenset(Source(Kind(k), v) for k, v in current)
    identity = Target(*target)
    decision = plan(
        Snapshot(identity, row["revision"], before, row["revoked"]),
        target=identity, expected_revision=revision, held=held,
        action=Action({"add": "grant", "expire": "release"}.get(action, action)),
        source=Source(Kind(kind), source_key), exclusive_exit=exclusive,
    )
    if isinstance(decision, Refusal):
        return "blocked"
    if (not renewing and decision.sources == before and decision.revoked == row["revoked"]
            and decision.discord is Delta.KEEP):
        return "unchanged"
    inserted = await conn.fetchval(
        """INSERT INTO grant_operation
           (target_id, request_id, expected_revision, action, kind, source_key, exclusive_exit, discord_delta, deadline)
           VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9) ON CONFLICT DO NOTHING RETURNING true""",
        key, request, revision, action, kind, source_key, exclusive, decision.discord.value, deadline
    )
    return "reserved" if inserted else "busy"


async def reserve(db, target, request, revision, change, *, held, exclusive=False):
    async with db.acquire() as conn, conn.transaction():
        return await _reserve(conn, target, request, revision, change, held=held, exclusive=exclusive)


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
           AND status='pending' RETURNING action, kind, source_key, deadline""",
        key, request, row["revision"], status
    )
    if operation is None:
        return "unchanged"
    action, kind, source, deadline = operation
    if confirmed:
        if action in ("add", "restore"):
            await conn.execute(
                """INSERT INTO grant_source VALUES ($1,$2,$3,$4)
                   ON CONFLICT (target_id, kind, source_key)
                   DO UPDATE SET expires_at=EXCLUDED.expires_at""",
                key, kind, source, deadline
            )
        elif action in ("release", "recalculate", "expire"):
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
                return await _reserve(conn, ONE, request, 0, MENU, held=False)

        results = await asyncio.gather(worker(left, a), worker(right, b))
    assert sorted(results) == ["busy", "reserved"]
    winner, loser = (a, b) if results[0] == "reserved" else (b, a)
    assert await reserve(db, ONE, winner, 0, MENU, held=False) == "pending"
    assert await reserve(db, ONE, winner, 0, XP, held=False) == "mismatch"
    assert await complete(db, loser) == "unchanged"
    assert await complete(db, winner, target=OTHER) == "unchanged"
    assert await complete(db, winner) == "confirmed"
    assert await complete(db, winner, False) == "unchanged"
    assert await reserve(db, ONE, winner, 0, MENU, held=False) == "confirmed"
    assert await reserve(db, ONE, loser, 0, XP, held=False) == "blocked"
    assert await sources(db) == {("menu", "1")}
    assert not await sources(db, OTHER)


async def test_interruption_rolls_back_completion_but_keeps_reservation(database):
    db = database
    request = uuid4()
    assert await reserve(db, ONE, request, 0, TIMER, held=False) == "reserved"
    with pytest.raises(asyncio.CancelledError):
        async with db.acquire() as conn, conn.transaction():
            assert await finish(conn, ONE, request, True) == "confirmed"
            raise asyncio.CancelledError
    assert not await sources(db)
    assert await reserve(db, ONE, request, 0, TIMER, held=False) == "pending"
    assert await complete(db, request, False) == "aborted"
    assert await reserve(db, ONE, request, 0, TIMER, held=False) == "aborted"
    assert await complete(db, request) == "unchanged"
    assert await reserve(db, ONE, uuid4(), 0, MENU, held=False) == "blocked"
    assert await reserve(db, ONE, uuid4(), 1, MENU, held=False) == "reserved"


async def test_timer_expiry_keeps_earned_access_and_revocation_fences_replay(database):
    db = database
    for revision, change in enumerate([TIMER, XP, END, REVOKE]):
        request = uuid4()
        assert await reserve(db, ONE, request, revision, change, held=revision > 0) == "reserved"
        assert await complete(db, request) == "confirmed"
        if change == END:
            assert await sources(db) == {("xp", "1")}
    assert not await sources(db)
    assert await reserve(db, ONE, uuid4(), 4, XP, held=False) == "blocked"


async def test_erasure_cascades_and_late_work_cannot_touch_rejoined_member(database):
    db = database
    request = uuid4()
    for target in (ONE, OTHER):
        assert await reserve(db, target, request, 0, XP, held=False) == "reserved"
        assert await complete(db, request, target=target) == "confirmed"
    pending = uuid4()
    assert await reserve(db, ONE, pending, 1, MENU, held=True) == "reserved"
    await db.execute("DELETE FROM grant_target WHERE guild_id=$1 AND member_id=$2", 11, 12)
    assert await db.fetchval("SELECT count(*) FROM grant_operation") == 1
    assert await db.fetchval("SELECT count(*) FROM grant_source") == 1
    assert await reserve(db, ONE, pending, 1, MENU, held=True) == "missing"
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
    assert await reserve(db, second, uuid4(), 0, TIMER, held=False) == "reserved"
    batch = uuid4()
    with pytest.raises(RuntimeError, match="busy"):
        async with db.acquire() as conn, conn.transaction():
            assert await _reserve(conn, ONE, batch, 0, MENU, held=False) == "reserved"
            result = await _reserve(conn, second, batch, 0, MENU, held=False)
            if result != "reserved":
                raise RuntimeError(result)
    assert await reserve(db, ONE, batch, 0, MENU, held=False) == "reserved"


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
        assert await reserve(db, ONE, request, revision, change, held=revision > 0) == "reserved"
        assert await complete(db, request) == "confirmed"
        if revision == 1:
            assert await sources(db) == {("reaction", one), ("reaction", two)}
    assert await sources(db) == {("reaction", two)}


async def test_failed_staff_restore_preserves_the_revocation_fence(database):
    db = database
    revoked, failed, restored = uuid4(), uuid4(), uuid4()
    assert await reserve(db, ONE, revoked, 0, REVOKE, held=False) == "reserved"
    assert await complete(db, revoked) == "confirmed"
    assert await reserve(db, ONE, uuid4(), 1, ("restore", "menu", "1"), held=False) == "blocked"
    assert await reserve(db, ONE, failed, 1, RESTORE, held=False) == "reserved"
    assert await complete(db, failed, False) == "aborted"
    assert not await sources(db)
    assert await reserve(db, ONE, uuid4(), 2, XP, held=False) == "blocked"
    assert await complete(db, failed) == "unchanged"
    assert await reserve(db, ONE, restored, 2, RESTORE, held=False) == "reserved"
    assert await complete(db, restored) == "confirmed"
    assert await sources(db) == {("staff", "1")}
    assert await complete(db, revoked) == "unchanged"
    assert await reserve(db, ONE, uuid4(), 3, XP, held=True) == "reserved"


@pytest.mark.parametrize("kind", ["xp", "tenure"])
async def test_earned_release_needs_explicit_recalculation(database, kind):
    db = database
    grant = uuid4()
    assert await reserve(db, ONE, grant, 0, ("add", kind, "1"), held=False) == "reserved"
    assert await complete(db, grant) == "confirmed"
    assert await reserve(db, ONE, uuid4(), 1, ("release", kind, "1"), held=True) == "blocked"
    assert await sources(db) == {(kind, "1")}
    request = uuid4()
    change = ("recalculate", kind, "1")
    assert await reserve(db, ONE, request, 1, change, held=True) == "reserved"
    assert await delta(db, request) == "remove"
    assert await complete(db, request) == "confirmed"
    assert not await sources(db)


async def delta(db, request, target=ONE):
    return await db.fetchval(
        """SELECT discord_delta FROM grant_operation JOIN grant_target USING(target_id)
           WHERE request_id=$1 AND guild_id=$2 AND member_id=$3 AND joined_at=$4 AND role_id=$5""",
        request, *target
    )


@pytest.mark.parametrize("menu_first", [False, True])
@pytest.mark.parametrize("other", [
    ("add", "menu", "2"), ("add", "reaction", "777:anchor"), XP,
    ("add", "tenure", "1"), TIMER, ("add", "welcome", "1"),
    ("add", "staff", "1"), ("add", "adventure", "1"), ("add", "rule", "1"),
])
async def test_exclusive_exit_and_shared_menu_release(database, other, menu_first):
    db = database
    for revision, change in enumerate([MENU, other] if menu_first else [other, MENU]):
        request = uuid4()
        assert await reserve(db, ONE, request, revision, change, held=revision > 0) == "reserved"
        assert await delta(db, request) == ("add" if revision == 0 else "keep")
        assert await complete(db, request) == "confirmed"

    exit_menu = ("release", "menu", "1")
    request = uuid4()
    assert await reserve(db, ONE, request, 2, exit_menu, held=True, exclusive=True) == "blocked"
    assert await delta(db, request) is None
    assert await reserve(db, ONE, uuid4(), 2, MENU, held=True) == "unchanged"
    assert await reserve(db, ONE, request, 2, exit_menu, held=True) == "reserved"
    assert await delta(db, request) == "keep"
    assert await reserve(db, ONE, request, 2, exit_menu, held=True, exclusive=True) == "mismatch"
    assert await complete(db, request) == "confirmed"
    assert await sources(db) == {other[1:3]}


async def test_unknown_origin_and_missing_access_require_review(database):
    db = database
    assert await reserve(db, ONE, uuid4(), 0, MENU, held=True) == "blocked"
    grant = uuid4()
    assert await reserve(db, ONE, grant, 0, MENU, held=False) == "reserved"
    assert await complete(db, grant) == "confirmed"
    assert await reserve(db, ONE, uuid4(), 1, XP, held=False) == "blocked"
    assert await reserve(db, ONE, uuid4(), 1, ("recalculate", "menu", "1"), held=True) == "blocked"
    assert await sources(db) == {("menu", "1")}
    revoke = uuid4()
    assert await reserve(db, ONE, revoke, 1, REVOKE, held=False) == "reserved"
    assert await delta(db, revoke) == "keep"
    assert await complete(db, revoke) == "confirmed"
    assert await reserve(db, ONE, uuid4(), 2, MENU, held=False) == "blocked"
    assert not await sources(db)


async def test_one_request_can_have_different_deltas_per_role(database):
    db = database
    second = (11, 12, JOIN, 14)
    await db.execute(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           VALUES ($1,$2,$3,$4)""", *second
    )
    first = uuid4()
    assert await reserve(db, ONE, first, 0, MENU, held=False) == "reserved"
    assert await complete(db, first) == "confirmed"
    batch = uuid4()
    async with db.acquire() as conn, conn.transaction():
        leaving = ("release", "menu", "1")
        result = await _reserve(conn, ONE, batch, 1, leaving, held=True, exclusive=True)
        assert result == "reserved"
        assert await _reserve(conn, second, batch, 0, MENU, held=False) == "reserved"
    assert await delta(db, batch) == "remove"
    assert await delta(db, batch, second) == "add"
    assert await complete(db, batch, target=second) == "confirmed"
    assert await complete(db, batch, target=second) == "unchanged"
    assert await complete(db, batch) == "confirmed"
    assert not await sources(db)
    assert await sources(db, second) == {("menu", "1")}


@pytest.mark.parametrize("renew_first", [False, True])
async def test_timer_renewal_and_expiry_serialize_across_workers(database, renew_first):
    db = database
    initial = uuid4()
    assert await reserve(db, ONE, initial, 0, TIMER, held=False) == "reserved"
    assert await complete(db, initial) == "confirmed"
    later = DUE + timedelta(hours=1)
    renew = (*TIMER[:3], later)
    expire = ("expire", "timer", "1", DUE)
    first, second = (renew, expire) if renew_first else (expire, renew)
    a, b = uuid4(), uuid4()
    async with db.acquire() as left, db.acquire() as right:
        assert left.get_server_pid() != right.get_server_pid()
        async with left.transaction():
            assert await _reserve(left, ONE, a, 1, first, held=True) == "reserved"
        # Discord is in flight, with no transaction held.
        async with right.transaction():
            assert await _reserve(right, ONE, b, 1, second, held=True) == "busy"
    assert await delta(db, a) == ("keep" if renew_first else "remove")
    assert await reserve(db, ONE, a, 1, first, held=True) == "pending"
    assert await reserve(db, ONE, a, 1, (*first[:3], JOIN), held=True) == "mismatch"
    assert await complete(db, a) == "confirmed"
    assert await reserve(db, ONE, b, 1, second, held=renew_first) == "blocked"
    if renew_first:
        assert await reserve(db, ONE, b, 2, expire, held=True) == "blocked"
        assert await reserve(db, ONE, b, 2, TIMER, held=True) == "blocked"
        assert await reserve(db, ONE, b, 2, renew, held=True) == "unchanged"
        assert await db.fetchval("SELECT expires_at FROM grant_source") == later
    else:
        assert not await sources(db)
        # New staff intent after observing the completed removal. Never
        # replay the blocked renewal against a new revision.
        fresh = uuid4()
        assert await reserve(db, ONE, fresh, 2, renew, held=False) == "reserved"
        assert await delta(db, fresh) == "add"
        assert await complete(db, fresh) == "confirmed"
        assert await complete(db, a) == "unchanged"
        assert await db.fetchval("SELECT expires_at FROM grant_source") == later


async def test_aborted_renewal_keeps_deadline_and_expiry_preserves_menu(database):
    db = database
    for revision, change in enumerate([TIMER, MENU]):
        request = uuid4()
        assert await reserve(db, ONE, request, revision, change, held=revision > 0) == "reserved"
        assert await complete(db, request) == "confirmed"
    renew = (*TIMER[:3], DUE + timedelta(minutes=5))
    request = uuid4()
    assert await reserve(db, ONE, request, 2, renew, held=True) == "reserved"
    assert await complete(db, request, False) == "aborted"
    assert await db.fetchval("SELECT expires_at FROM grant_source WHERE kind='timer'") == DUE
    sweep = uuid4()
    late = ("expire", "timer", "1", DUE + timedelta(seconds=1))
    assert await reserve(db, ONE, sweep, 3, late, held=True) == "reserved"
    assert await delta(db, sweep) == "keep"
    assert await complete(db, sweep) == "confirmed"
    assert await sources(db) == {("menu", "1")}


async def test_member_request_cannot_grow_or_move_to_another_role(database):
    db = database
    second = (11, 12, JOIN, 14)
    await db.execute(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           VALUES ($1,$2,$3,$4)""", *second
    )
    request = uuid4()
    assert await reserve(db, ONE, request, 0, MENU, held=False) == "reserved"
    assert await reserve(db, second, request, 0, MENU, held=False) == "mismatch"
    assert await reserve(db, second, uuid4(), 0, MENU, held=False) == "busy"
    assert await complete(db, request) == "confirmed"
    assert await reserve(db, second, request, 0, MENU, held=False) == "mismatch"
    assert await reserve(db, second, uuid4(), 0, MENU, held=False) == "reserved"

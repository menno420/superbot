"""Disposable PostgreSQL contract, deliberately outside the startup migration chain.

The tiny writers below exercise policy under a target lock. The caller still owns
authorization, fresh Discord evidence and reconciliation before confirmation.
"""

from __future__ import annotations

import asyncio
import json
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
ONE = (11, 12, JOIN, 13, uuid4())
OTHER = (21, 12, JOIN, 13, uuid4())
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
                "INSERT INTO grant_member VALUES ($1,$2,$3,$4)", [_membership(ONE), _membership(OTHER)]
            )
            await db.executemany(
                """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
                   VALUES ($1,$2,$3,$4)""", [ONE[:4], OTHER[:4]]
            )
            yield db
        finally:
            await db.execute(f'DROP SCHEMA "{schema}" CASCADE')


def _membership(target):
    # The final field travels with the original callback. Never refresh it.
    guild, member, joined, _, enrollment = target
    return guild, member, joined, enrollment


async def _erase(db, member):
    """Trusted request scoped to the enrollment authorized at intake."""
    return bool(await db.fetchval(
        """DELETE FROM grant_member
           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND enrollment=$4 RETURNING true""",
        *member
    ))


async def _lock_member(conn, member):
    return await conn.fetchval(
        """SELECT true FROM grant_member
           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND enrollment=$4 FOR UPDATE""", *member
    )


async def _lock(conn, target):
    return await conn.fetchrow(
        """SELECT target_id, revision, revoked, retired FROM grant_target
           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND role_id=$4
           FOR UPDATE""", *target[:4]
    )


async def _needs_review(conn, member):
    """Under the member lock, compare full identities, including missing requests."""
    return await conn.fetchval(
        """WITH expected AS (
               SELECT request_id, role_ids FROM grant_request
               WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3
           ), actual AS (
               SELECT request_id, array_agg(role_id ORDER BY role_id) AS recorded,
                      bool_or(status='confirmed') AND bool_or(status='aborted') AS mixed,
                      bool_or(retired AND status='pending') AS uncertain
               FROM grant_operation JOIN grant_target USING(target_id)
               WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3
               GROUP BY request_id
           )
           SELECT (SELECT count(*) FROM expected) <> (
               SELECT request_count FROM grant_member
               WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3
           ) OR EXISTS (
               SELECT FROM expected FULL JOIN actual USING(request_id)
               WHERE role_ids IS DISTINCT FROM recorded OR mixed OR uncertain
           )""",
        *member
    )


async def retire(conn, target):
    """Trusted deletion of an exact role ID. Never synthesize a remote outcome."""
    async with conn.transaction():
        if await conn.fetchval("SHOW transaction_isolation") != "read committed":
            return "blocked"
        if not await _lock_member(conn, _membership(target)):
            return "missing"
        row = await _lock(conn, target)
        if row is None:
            return "missing"
        if row["retired"]:
            return "unchanged"
        await conn.execute(
            "UPDATE grant_target SET retired=true, revision=revision+1 WHERE target_id=$1",
            row["target_id"]
        )
        await conn.execute("DELETE FROM grant_source WHERE target_id=$1", row["target_id"])
        return "retired"


class _Refused(Exception):
    """Roll back all new sub-operations together, even inside another transaction."""


async def _reserve(conn, target, request, revision, change, *, held, exclusive=False):
    return await _batch(conn, request, [(target, revision, change, held, exclusive)])


async def _batch(conn, request, steps):
    """Reserve the complete request. Only 'reserved' permits first dispatch."""
    if not steps:
        return "blocked"
    member = steps[0][0][:3]
    enrollment = _membership(steps[0][0])
    steps = sorted(steps, key=lambda step: step[0][3])
    roles = [step[0][3] for step in steps]
    if len(set(roles)) != len(roles) or any(
        _membership(step[0]) != enrollment for step in steps
    ):
        return "blocked"
    try:
        async with conn.transaction():
            if await conn.fetchval("SHOW transaction_isolation") != "read committed":
                return "blocked"
            if not await _lock_member(conn, enrollment):
                return "missing"
            manifest = await conn.fetchval(
                """SELECT role_ids FROM grant_request
                   WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND request_id=$4""",
                *member, request
            )
            if manifest is not None and manifest != roles:
                return "mismatch"
            if await _needs_review(conn, member):
                return "review"
            if manifest is None:
                if await conn.fetchval(
                    """SELECT true FROM grant_operation JOIN grant_target USING(target_id)
                       WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND status='pending'""",
                    *member
                ):
                    return "busy"
                await conn.execute(
                    "INSERT INTO grant_request VALUES ($1,$2,$3,$4,$5)", *member, request, roles
                )
                await conn.execute(
                    """UPDATE grant_member SET request_count=request_count+1
                       WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3""",
                    *member
                )
            statuses = set()
            for step in steps:
                result = await _step(conn, request, *step, replay=manifest is not None)
                if result == "unchanged" and len(steps) > 1:
                    raise _Refused("blocked")
                if result not in {"reserved", "pending", "confirmed", "aborted"}:
                    raise _Refused(result)
                statuses.add(result)
            if "pending" in statuses:
                return "pending"
            return statuses.pop() if len(statuses) == 1 else "review"
    except _Refused as refusal:
        return refusal.args[0]


async def _step(conn, request, target, revision, change, held, exclusive, *, replay):
    row = await _lock(conn, target)
    if row is None:
        return "missing"
    if row["retired"]:
        return "retired"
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
    if replay:
        if receipt is None:
            return "review"
        if tuple(receipt)[1:] != (revision, action, kind, source_key, exclusive, deadline):
            return "mismatch"
        return receipt["status"]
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
    identity = Target(*target[:4])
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
    """Use the same member-before-target lock order as reservation."""
    if not conn.is_in_transaction():
        return "blocked"
    if await conn.fetchval("SHOW transaction_isolation") != "read committed":
        return "blocked"
    if not await _lock_member(conn, _membership(target)):
        return "missing"
    if await _needs_review(conn, target[:3]):
        return "review"
    row = await _lock(conn, target)
    if row is None:
        return "missing"
    if row["retired"]:
        return "retired"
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
           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND role_id=$4""", *target[:4]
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
    assert await _erase(db, _membership(ONE))
    assert await db.fetchval("SELECT count(*) FROM grant_request") == 1
    assert await db.fetchval("SELECT count(*) FROM grant_operation") == 1
    assert await db.fetchval("SELECT count(*) FROM grant_source") == 1
    assert await reserve(db, ONE, pending, 1, MENU, held=True) == "missing"
    new = (11, 12, JOIN + timedelta(microseconds=1), 13, uuid4())
    await db.execute("INSERT INTO grant_member VALUES ($1,$2,$3,$4)", *_membership(new))
    await db.execute(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           VALUES ($1,$2,$3,$4)""", *new[:4]
    )
    assert await complete(db, pending) == "missing"
    assert await complete(db, pending, target=new) == "unchanged"
    assert not await sources(db, new)
    assert await sources(db, OTHER) == {("xp", "1")}


async def test_batch_refusal_rolls_back_first_reservation(database):
    db = database
    second = (*ONE[:3], 14, ONE[4])
    await db.execute(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           VALUES ($1,$2,$3,$4)""", *second[:4]
    )
    batch = uuid4()
    steps = [(ONE, 0, MENU, False, False), (second, 0, XP, True, False)]
    async with db.acquire() as conn, conn.transaction():
        assert await _batch(conn, batch, steps) == "blocked"
        assert not await conn.fetchval("SELECT count(*) FROM grant_request")
        assert not await conn.fetchval("SELECT count(*) FROM grant_operation")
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
        request, *target[:4]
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
    second = (*ONE[:3], 14, ONE[4])
    await db.execute(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           VALUES ($1,$2,$3,$4)""", *second[:4]
    )
    first = uuid4()
    assert await reserve(db, ONE, first, 0, MENU, held=False) == "reserved"
    assert await complete(db, first) == "confirmed"
    batch = uuid4()
    leaving = ("release", "menu", "1")
    steps = [(ONE, 1, leaving, True, True), (second, 0, MENU, False, False)]
    async with db.acquire() as conn:
        assert await _batch(conn, batch, steps) == "reserved"
        assert await _batch(conn, batch, steps[::-1]) == "pending"
        assert await _batch(conn, batch, steps[:1]) == "mismatch"
        changed = [steps[0], (second, 0, XP, False, False)]
        assert await _batch(conn, batch, changed) == "mismatch"
    assert await delta(db, batch) == "remove"
    assert await delta(db, batch, second) == "add"
    assert await complete(db, batch, target=second) == "confirmed"
    assert await complete(db, batch, target=second) == "unchanged"
    assert await reserve(db, second, uuid4(), 1, XP, held=True) == "busy"
    async with db.acquire() as conn:
        assert await _batch(conn, batch, steps) == "pending"
    assert await complete(db, batch) == "confirmed"
    async with db.acquire() as conn:
        assert await _batch(conn, batch, steps[::-1]) == "confirmed"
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
    second = (*ONE[:3], 14, ONE[4])
    await db.execute(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           VALUES ($1,$2,$3,$4)""", *second[:4]
    )
    request = uuid4()
    assert await reserve(db, ONE, request, 0, MENU, held=False) == "reserved"
    assert await reserve(db, second, request, 0, MENU, held=False) == "mismatch"
    assert await reserve(db, second, uuid4(), 0, MENU, held=False) == "busy"
    assert await complete(db, request) == "confirmed"
    assert await reserve(db, second, request, 0, MENU, held=False) == "mismatch"
    assert await reserve(db, second, uuid4(), 0, MENU, held=False) == "reserved"


@pytest.mark.parametrize("same_request", [True, False])
async def test_two_workers_reserve_disjoint_roles_for_one_member(database, same_request):
    db = database
    second = (*ONE[:3], 14, ONE[4])
    await db.execute(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           VALUES ($1,$2,$3,$4)""", *second[:4]
    )
    a = uuid4()
    b = a if same_request else uuid4()
    async with db.acquire() as left, db.acquire() as right:
        assert left.get_server_pid() != right.get_server_pid()
        results = await asyncio.gather(
            _reserve(left, ONE, a, 0, MENU, held=False),
            _reserve(right, second, b, 0, XP, held=False),
        )
    assert sorted(results) == ["mismatch" if same_request else "busy", "reserved"]
    assert await db.fetchval("SELECT count(*) FROM grant_request") == 1
    assert await db.fetchval("SELECT count(*) FROM grant_operation") == 1
    assert await reserve(db, OTHER, a, 0, MENU, held=False) == "reserved"


async def test_reject_duplicate_and_cross_membership_steps(database):
    db = database
    step = (ONE, 0, MENU, False, False)
    async with db.acquire() as conn:
        for target in [
            ONE, OTHER, (11, 12, DUE, 14, ONE[4]), (11, 15, JOIN, 14, ONE[4]),
            (*ONE[:3], 14, uuid4()),
        ]:
            steps = [step, (target, 0, XP, False, False)]
            assert await _batch(conn, uuid4(), steps) == "blocked"
    assert not await db.fetchval("SELECT count(*) FROM grant_request")


async def test_mixed_noop_cannot_report_success_or_keep_partial_work(database):
    db = database
    second = (*ONE[:3], 14, ONE[4])
    await db.execute(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           VALUES ($1,$2,$3,$4)""", *second[:4]
    )
    seed = uuid4()
    assert await reserve(db, second, seed, 0, MENU, held=False) == "reserved"
    assert await complete(db, seed, target=second) == "confirmed"
    steps = [(ONE, 0, XP, False, False), (second, 1, MENU, True, False)]
    async with db.acquire() as conn:
        assert await _batch(conn, uuid4(), steps) == "blocked"
    assert await db.fetchval("SELECT count(*) FROM grant_operation") == 1
    assert await db.fetchval("SELECT count(*) FROM grant_request") == 1


@pytest.mark.parametrize("incoming_first", [False, True])
async def test_mixed_delivery_stops_fresh_writes(database, incoming_first):
    db = database
    second = (*ONE[:3], 14, ONE[4])
    await db.execute(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           VALUES ($1,$2,$3,$4)""", *second[:4]
    )
    seed, batch = uuid4(), uuid4()
    assert await reserve(db, ONE, seed, 0, MENU, held=False) == "reserved"
    assert await complete(db, seed) == "confirmed"
    steps = [(ONE, 1, ("release", "menu", "1"), True, True), (second, 0, MENU, False, False)]
    first, last = (second, ONE) if incoming_first else (ONE, second)
    async with db.acquire() as conn:
        assert await _batch(conn, batch, steps) == "reserved"
        assert await complete(db, batch, target=first) == "confirmed"
        assert await _batch(conn, batch, steps[::-1]) == "pending"
        assert await complete(db, batch, False, last) == "aborted"
        for order in (steps, steps[::-1]):
            assert await _batch(conn, batch, order) == "review"
    expected = {("menu", "1")} if incoming_first else set()
    assert await sources(db) == expected
    assert await sources(db, second) == expected
    assert await reserve(db, second, uuid4(), 1, XP, held=incoming_first) == "review"
    assert await db.fetchval("SELECT count(*) FROM grant_operation") == 3


async def test_member_lock_is_local_and_rejects_stale_snapshot(database):
    db = database
    other = (11, 15, JOIN, 13, uuid4())
    await db.execute("INSERT INTO grant_member VALUES ($1,$2,$3,$4)", *_membership(other))
    await db.execute(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           VALUES ($1,$2,$3,$4)""", *other[:4]
    )
    request = uuid4()
    async with db.acquire() as left, db.acquire() as right:
        async with left.transaction(isolation="repeatable_read"):
            assert await _reserve(left, ONE, request, 0, MENU, held=False) == "blocked"
            assert await finish(left, ONE, request, True) == "blocked"
            assert await retire(left, ONE) == "blocked"
        async with left.transaction(), right.transaction():
            await right.execute("SET LOCAL lock_timeout='2s'")
            assert await _reserve(left, ONE, request, 0, MENU, held=False) == "reserved"
            assert await _reserve(right, other, request, 0, XP, held=False) == "reserved"


async def test_completing_a_step_waits_for_the_member_guard(database):
    db = database
    batch = uuid4()
    assert await reserve(db, ONE, batch, 0, MENU, held=False) == "reserved"
    async with db.acquire() as left, db.acquire() as right:
        async with left.transaction():
            assert await _lock_member(left, _membership(ONE))
            # Only the membership row is locked. A target-only UPDATE
            # could change a pending result between the guard's reads.
            with pytest.raises(asyncpg.LockNotAvailableError):
                async with right.transaction():
                    await right.execute("SET LOCAL lock_timeout='100ms'")
                    await finish(right, ONE, batch, False)
    assert await reserve(db, ONE, batch, 0, MENU, held=False) == "pending"
    assert await complete(db, batch, False) == "aborted"


@pytest.mark.parametrize("lost", ["confirmed", "aborted", "both"])
async def test_lost_target_cannot_hide_a_mixed_request(database, lost):
    db = database
    second, fresh = (*ONE[:3], 14, ONE[4]), (*ONE[:3], 15, ONE[4])
    await db.executemany(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           VALUES ($1,$2,$3,$4)""", [second[:4], fresh[:4]]
    )
    batch = uuid4()
    steps = [(ONE, 0, MENU, False, False), (second, 0, XP, False, False)]
    async with db.acquire() as conn:
        assert await _batch(conn, batch, steps) == "reserved"
    assert await complete(db, batch) == "confirmed"
    assert await complete(db, batch, False, second) == "aborted"

    # Fault injection: a destructive cleanup cascades away one or both receipts.
    ids = {"confirmed": [13], "aborted": [14], "both": [13, 14]}[lost]
    await db.execute(
        "DELETE FROM grant_target WHERE guild_id=11 AND role_id=ANY($1::bigint[])", ids
    )
    assert await reserve(db, fresh, uuid4(), 0, MENU, held=False) == "review"
    assert await db.fetchval("SELECT count(*) FROM grant_request") == 1
    assert await reserve(db, OTHER, batch, 0, XP, held=False) == "reserved"


@pytest.mark.parametrize("damage", ["missing", "substituted"])
async def test_bad_manifest_fences_completion_and_new_requests(database, damage):
    db = database
    request = uuid4()
    assert await reserve(db, ONE, request, 0, TIMER, held=False) == "reserved"
    if damage == "missing":
        await db.execute("DELETE FROM grant_request WHERE request_id=$1", request)
    else:
        await db.execute("UPDATE grant_request SET role_ids='{14}' WHERE request_id=$1", request)
    assert await complete(db, request) == "review"
    assert await reserve(db, ONE, uuid4(), 0, MENU, held=False) == "review"
    assert not await sources(db)
    assert await db.fetchval("SELECT status FROM grant_operation") == "pending"


async def test_retirement_keeps_receipts_and_never_adopts_a_replacement(database):
    db = database
    request = uuid4()
    assert await reserve(db, ONE, request, 0, TIMER, held=False) == "reserved"
    assert await complete(db, request) == "confirmed"
    async with db.acquire() as conn:
        with pytest.raises(asyncio.CancelledError):
            async with conn.transaction():
                assert await retire(conn, ONE) == "retired"
                raise asyncio.CancelledError
        assert await sources(db) == {("timer", "1")}
        assert await retire(conn, ONE) == "retired"
        assert await retire(conn, ONE) == "unchanged"
    assert not await sources(db)
    assert await db.fetchval("SELECT revision FROM grant_target WHERE retired") == 2
    assert await db.fetchval("SELECT status FROM grant_operation") == "confirmed"
    assert await reserve(db, ONE, request, 0, TIMER, held=False) == "retired"
    assert await reserve(db, ONE, uuid4(), 2, XP, held=False) == "retired"

    replacement = (*ONE[:3], 14, ONE[4])
    await db.execute(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           VALUES ($1,$2,$3,$4)""", *replacement[:4]
    )
    assert await reserve(db, replacement, request, 0, TIMER, held=False) == "mismatch"
    assert not await sources(db, replacement)
    assert await reserve(db, replacement, uuid4(), 0, MENU, held=False) == "reserved"


async def test_pending_retirement_requires_review_until_erasure(database):
    db = database
    request = uuid4()
    for target in (ONE, OTHER):
        assert await reserve(db, target, request, 0, XP, held=False) == "reserved"
    async with db.acquire() as left, db.acquire() as right:
        async with left.transaction():
            assert await _lock_member(left, _membership(ONE))
            with pytest.raises(asyncpg.LockNotAvailableError):
                async with right.transaction():
                    await right.execute("SET LOCAL lock_timeout='100ms'")
                    await retire(right, ONE)
        assert await retire(right, ONE) == "retired"
    assert await complete(db, request) == "review"
    assert await complete(db, request, False) == "review"
    assert await reserve(db, ONE, request, 0, XP, held=False) == "review"
    assert await db.fetchval("SELECT count(*) FROM grant_operation WHERE status='pending'") == 2
    assert await complete(db, request, target=OTHER) == "confirmed"
    assert await _erase(db, _membership(ONE))
    for table in ("grant_member", "grant_request", "grant_target", "grant_operation", "grant_source"):
        assert await db.fetchval(f"SELECT count(*) FROM {table}") == 1
    assert await complete(db, request) == "missing"
    assert await sources(db, OTHER) == {("xp", "1")}


async def test_unprotected_completion_cannot_commit_a_partial_receipt(database):
    db = database
    request = uuid4()
    assert await reserve(db, ONE, request, 0, MENU, held=False) == "reserved"
    async with db.acquire() as conn:
        assert await finish(conn, ONE, request, True) == "blocked"
        assert not await sources(db)
        with pytest.raises(asyncpg.CheckViolationError):
            async with conn.transaction():
                await conn.execute(
                    "ALTER TABLE grant_source ADD CHECK (kind <> 'menu')"
                )
                await finish(conn, ONE, request, True)
    assert not await sources(db)
    assert await reserve(db, ONE, request, 0, MENU, held=False) == "pending"
    assert await complete(db, request) == "confirmed"
    assert await sources(db) == {("menu", "1")}


async def _snapshot(db, member):
    """Single statement projection for private delivery. No raw ledger fields."""
    return await db.fetchval(
        """SELECT jsonb_build_object(
               'guild_id', m.guild_id::text, 'member_id', m.member_id::text, 'joined_at', m.joined_at,
               'roles', ARRAY(SELECT jsonb_build_object(
                   'role_id', t.role_id::text, 'revoked', t.revoked, 'retired', t.retired,
                   'sources', ARRAY(SELECT jsonb_build_object(
                       'kind', s.kind, 'expires_at', s.expires_at) FROM grant_source s
                       WHERE s.target_id=t.target_id ORDER BY kind,source_key),
                   'operations', ARRAY(SELECT jsonb_build_object(
                       'action', o.action, 'kind', o.kind, 'status', o.status,
                       'deadline', o.deadline) FROM grant_operation o
                       WHERE o.target_id=t.target_id ORDER BY request_id))
                   FROM grant_target t
                   WHERE (t.guild_id,t.member_id,t.joined_at)=(m.guild_id,m.member_id,m.joined_at)
                   ORDER BY role_id))
           FROM grant_member m
           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND enrollment=$4""",
        *member
    )


async def _private_handoff(conn, member, *, authenticated_scope):
    """Caller owns the private sink and its short transaction. No HTTP under lock.

    The scope comes from the authenticated guild and recipient, never callback
    parameters. Resolve at handoff, never cache a snapshot in a queue.
    """
    if not conn.is_in_transaction() or authenticated_scope != member[:2]:
        return None
    if await conn.fetchval("SHOW transaction_isolation") != "read committed":
        return None
    if not await _lock_member(conn, member):
        return None
    return await _snapshot(conn, member)


async def test_snapshot_during_completion_and_after_erasure(database):
    db = database
    request = uuid4()
    for target, change in ((ONE, TIMER), (OTHER, XP)):
        assert await reserve(db, target, request, 0, change, held=False) == "reserved"
    assert await complete(db, request, target=OTHER) == "confirmed"
    other = await _snapshot(db, _membership(OTHER))
    async with db.acquire() as conn, conn.transaction():
        assert await finish(conn, ONE, request, True) == "confirmed"
        # Another connection sees the pre-commit receipt and no source.
        pending = json.loads(await _snapshot(db, _membership(ONE)))
        assert pending["guild_id"] == str(ONE[0])
        role, = pending["roles"]
        assert role["operations"][0]["status"] == "pending"
        assert not role["sources"]
    result = json.loads(await _snapshot(db, _membership(ONE)))
    role, = result["roles"]
    operation, = role["operations"]
    source, = role["sources"]
    assert operation["status"] == "confirmed"
    assert source["kind"] == "timer"
    assert source["expires_at"] == operation["deadline"]
    assert await _snapshot(db, (11, 12, JOIN + timedelta(seconds=1), ONE[4])) is None
    assert await _erase(db, _membership(ONE))
    assert await _snapshot(db, _membership(ONE)) is None
    assert await _snapshot(db, _membership(OTHER)) == other


@pytest.mark.parametrize("confirmed", [None, False, True])
async def test_missing_manifest_and_all_receipts_quarantine_member(database, confirmed):
    db = database
    request = uuid4()
    assert await reserve(db, ONE, request, 0, MENU, held=False) == "reserved"
    if confirmed is not None:
        assert await complete(db, request, confirmed) == ("confirmed" if confirmed else "aborted")
    # Both sides of the old FULL JOIN now agree on an empty set.
    await db.execute("DELETE FROM grant_request WHERE request_id=$1", request)
    await db.execute("DELETE FROM grant_operation WHERE request_id=$1", request)
    assert await reserve(db, ONE, request, 0, MENU, held=False) == "review"
    assert await reserve(db, ONE, uuid4(), int(confirmed is not None), XP, held=bool(confirmed)) == "review"
    assert await complete(db, request) == "review"
    assert await reserve(db, OTHER, request, 0, MENU, held=False) == "reserved"


async def test_same_join_after_erasure_rejects_old_callbacks(database):
    db = database
    request = uuid4()
    assert await reserve(db, ONE, request, 0, MENU, held=False) == "reserved"
    assert await _erase(db, _membership(ONE))
    fresh = (*ONE[:4], uuid4())
    await db.execute("INSERT INTO grant_member VALUES ($1,$2,$3,$4)", *_membership(fresh))
    await db.execute(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           VALUES ($1,$2,$3,$4)""", *fresh[:4]
    )
    assert await reserve(db, ONE, request, 0, MENU, held=False) == "missing"
    assert await reserve(db, fresh, request, 0, XP, held=False) == "reserved"
    assert await complete(db, request) == "missing"
    async with db.acquire() as conn, conn.transaction():
        assert await retire(conn, ONE) == "missing"
        assert await _private_handoff(conn, _membership(ONE), authenticated_scope=ONE[:2]) is None
    assert await complete(db, request, target=fresh) == "confirmed"
    assert not await _erase(db, _membership(ONE))
    assert await sources(db, fresh) == {("xp", "1")}


async def test_private_export_rechecks_recipient_and_serializes_erasure(database):
    db = database
    request = uuid4()
    change = ("add", "menu", "internal-key")
    assert await reserve(db, ONE, request, 0, change, held=False) == "reserved"
    assert await complete(db, request) == "confirmed"
    member = _membership(ONE)
    async with db.acquire() as left, db.acquire() as right:
        assert await _private_handoff(left, member, authenticated_scope=ONE[:2]) is None
        async with left.transaction():
            for wrong in [(11, 15), OTHER[:2]]:
                assert await _private_handoff(left, member, authenticated_scope=wrong) is None
            value = await _private_handoff(left, member, authenticated_scope=ONE[:2])
            assert all(key not in value for key in ("internal-key", str(request), str(ONE[4])))
            result = json.loads(value)
            assert set(result) == {"guild_id", "member_id", "joined_at", "roles"}
            assert (result["guild_id"], result["member_id"]) == ("11", "12")
            role, = result["roles"]
            assert role == {
                "role_id": "13", "revoked": False, "retired": False,
                "sources": [{"kind": "menu", "expires_at": None}],
                "operations": [{"kind": "menu", "action": "add", "status": "confirmed", "deadline": None}],
            }
            with pytest.raises(asyncpg.LockNotAvailableError):
                async with right.transaction():
                    await right.execute("SET LOCAL lock_timeout='100ms'")
                    assert await _erase(right, member)
        assert await _erase(right, member)
        async with left.transaction():
            assert await _private_handoff(left, member, authenticated_scope=ONE[:2]) is None

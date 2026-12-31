"""Disposable PostgreSQL contract, deliberately outside the startup migration chain.

The tiny writers below exercise policy under a target lock. The caller still owns
authorization, fresh Discord evidence and reconciliation before confirmation.
"""

from __future__ import annotations

import asyncio
import json
import os
from itertools import permutations
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

import asyncpg
import pytest
import pytest_asyncio

from services.role_grant_ledger import EarnedLedger, GrantLedgerStore, _identity, _wire, decide
from utils.db import role_grant_store as store
from utils.db.role_grant_store import (
    WINDOW, _finish as finish, _lock, _lock_member, _membership, _needs_review, _pending,
)
from services.role_grants_service import Observation, Reservation, coordinate_grants
from services.role_grant_policy import (
    Evidence, HOLDER, STAFF, SYSTEM,
    Action,
    Delta,
    Intent,
    Kind,
    Refusal,
    Snapshot,
    Source,
    Target,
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


async def _erase(db, member):
    """Trusted request scoped to the enrollment authorized at intake."""
    return bool(await db.fetchval(
        """DELETE FROM grant_member
           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND enrollment=$4 RETURNING true""",
        *member
    ))


async def _seal(db, enrollment):
    async with db.acquire() as conn, conn.transaction():
        return await _seal_locked(conn, enrollment)


async def _seal_locked(conn, enrollment):
    """Discard terminal detail only. No pending, mixed or damaged window can seal."""
    if not conn.is_in_transaction() or await conn.fetchval("SHOW transaction_isolation") != "read committed":
        return "blocked"
    if not await _lock_member(conn, enrollment):
        return "missing"
    member = enrollment[:3]
    if await _needs_review(conn, member):
        return "review"
    if await _pending(conn, member):
        return "busy"
    await conn.execute(
        """DELETE FROM grant_operation o USING grant_target t
           WHERE o.target_id=t.target_id AND t.guild_id=$1 AND t.member_id=$2 AND t.joined_at=$3""",
        *member
    )
    await conn.execute(
        """UPDATE grant_request SET role_ids=NULL,evidence=NULL
           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND role_ids IS NOT NULL""",
        *member
    )
    await conn.execute(
        """UPDATE grant_member SET sealed_through=request_count, open_events='{}'
           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3""",
        *member
    )
    return "sealed"


async def retire(conn, target):
    """Trusted deletion of an exact role ID. Never synthesize a remote outcome."""
    async with conn.transaction():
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
            return "unchanged"
        await conn.execute(
            """UPDATE grant_target SET retired=true, revision=revision+1, source_witness='[]',
                      state_witness=jsonb_build_array(role_id, revision+1, revoked, true, last_revoke)
               WHERE target_id=$1""",
            row["target_id"]
        )
        await conn.execute("DELETE FROM grant_source WHERE target_id=$1", row["target_id"])
        return "retired"


async def _reserve(conn, target, request, revision, change, *, held, exclusive=False, clock=JOIN):
    return await _batch(conn, request, [(target, revision, change, held, exclusive)], clock=clock)


def _intent(step):
    target, revision, change, held, exclusive = step
    if type(held) is not bool:
        raise ValueError("Current role membership is unknown")
    if type(change) not in (tuple, list) or len(change) not in (3, 4):
        raise ValueError("Invalid producer payload")
    action, kind, key, *times = change
    if action not in {"add", "release", "expire", "recalculate", "revoke", "restore"}:
        raise ValueError("Invalid producer verb")
    if len(times) > 1 or (action == "expire" and not times) or (times and times[0] is None):
        raise ValueError("Invalid deadline")
    if times and action not in ("add", "expire"):
        raise ValueError("Unexpected deadline")
    return Intent(
        Target(*target[:4]), target[4], revision,
        Action({"add": "grant", "expire": "release"}.get(action, action)),
        Source(Kind(kind), key), exclusive, times[0] if times else None,
    )


async def _batch(conn, request, steps, *, clock=JOIN):
    return await store._reserve(conn, request, steps, clock, decide)


async def reserve(db, target, request, revision, change, *, held, exclusive=False, clock=JOIN):
    async with db.acquire() as conn, conn.transaction():
        return await _reserve(conn, target, request, revision, change, held=held, exclusive=exclusive, clock=clock)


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
    assert await reserve(db, ONE, loser, 0, XP, held=False) == "sealed"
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
        assert not await conn.fetchval("SELECT count(ordinal) FROM grant_request")
        assert not await conn.fetchval("SELECT count(*) FROM grant_operation")
    assert await reserve(db, ONE, batch, 0, MENU, held=False) == "sealed"
    assert await reserve(db, ONE, uuid4(), 0, MENU, held=False) == "reserved"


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
    assert await reserve(db, ONE, request, 2, exit_menu, held=True) == "sealed"
    request = uuid4()  # A separate, non-exclusive action.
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
            assert await _reserve(left, ONE, a, 1, first, held=True, clock=DUE) == "reserved"
        # Discord is in flight, with no transaction held.
        async with right.transaction():
            assert await _reserve(right, ONE, b, 1, second, held=True) == "busy"
    assert await delta(db, a) == ("keep" if renew_first else "remove")
    assert await reserve(db, ONE, a, 1, first, held=True) == "pending"
    assert await reserve(db, ONE, a, 1, (*first[:3], JOIN), held=True) == "mismatch"
    assert await complete(db, a) == "confirmed"
    assert await reserve(db, ONE, b, 1, second, held=renew_first) == "sealed"
    if renew_first:
        assert await reserve(db, ONE, uuid4(), 2, expire, held=True, clock=later) == "blocked"
        assert await reserve(db, ONE, uuid4(), 2, TIMER, held=True) == "blocked"
        assert await reserve(db, ONE, uuid4(), 2, renew, held=True) == "unchanged"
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
    late = DUE + timedelta(seconds=1)
    async with db.acquire() as conn:
        step = (ONE, 3, ("expire", "timer", "1", DUE), True, False)
        assert await _batch(conn, sweep, [step], clock=late) == "reserved"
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
    assert await db.fetchval("SELECT count(ordinal) FROM grant_request") == 1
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
    # Only the duplicate role had one valid, unambiguous membership.
    assert await db.fetchval("SELECT count(*) FROM grant_request") == 1
    assert not await db.fetchval("SELECT count(ordinal) FROM grant_request")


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
    assert await db.fetchval("SELECT count(ordinal) FROM grant_request") == 1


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
    rejected = uuid4()
    assert await reserve(db, fresh, rejected, 0, MENU, held=False) == "review"
    assert await db.fetchval("SELECT count(ordinal) FROM grant_request") == 1
    assert await db.fetchval(
        "SELECT ordinal IS NULL FROM grant_request WHERE request_id=$1", rejected
    )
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


class _ExportTooLarge(Exception):
    """Stop instead of sending a partial export as if it were complete."""


async def _snapshot(db, member, *, after=0):
    """Read one bounded page plus overflow sentinels. Serialize no internal keys."""
    value = await db.fetchval(
        """SELECT jsonb_build_object(
               'guild_id', m.guild_id::text, 'member_id', m.member_id::text, 'joined_at', m.joined_at,
               'roles', ARRAY(SELECT jsonb_build_object(
                   'role_id', t.role_id::text, 'revoked', t.revoked, 'retired', t.retired,
                   'sources', ARRAY(SELECT jsonb_build_object(
                       'kind', s.kind, 'expires_at', s.expires_at) FROM grant_source s
                       WHERE s.target_id=t.target_id ORDER BY kind,source_key LIMIT 33),
                   'crossings', ARRAY(SELECT jsonb_build_object(
                       'kind', c.kind, 'threshold', c.threshold, 'before', c.previous_value,
                       'after', c.current_value, 'eligible_at_intake', c.eligible)
                       FROM grant_earned_crossing c WHERE c.target_id=t.target_id
                       AND c.enrollment=m.enrollment ORDER BY c.event LIMIT 33),
                   'operations', ARRAY(SELECT jsonb_build_object(
                       'action', o.action, 'kind', o.kind, 'status', o.status,
                       'deadline', o.deadline) FROM grant_operation o
                       WHERE o.target_id=t.target_id ORDER BY request_id LIMIT 33))
                   FROM grant_target t
                   WHERE (t.guild_id,t.member_id,t.joined_at)=(m.guild_id,m.member_id,m.joined_at)
                     AND t.role_id>$5 ORDER BY role_id LIMIT 9))
           FROM grant_member m
           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND enrollment=$4""",
        *member, after
    )
    return value


async def _private_handoff(conn, member, *, authenticated_scope, cursor=None):
    """Queue only a server-side cursor, never a payload. Reauthorize at each handoff.

    Return (private JSON, next cursor or None). No HTTP under lock. A response
    already in flight cannot be recalled. The cursor never goes to Discord.
    """
    if not conn.is_in_transaction() or authenticated_scope != member[:2]:
        return None
    if await conn.fetchval("SHOW transaction_isolation") != "read committed":
        return None
    if not await _lock_member(conn, member) or await _needs_review(conn, member[:3]):
        return None
    version = await conn.fetchrow(
        """SELECT request_count,sealed_through,projection_revision FROM grant_member
           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND enrollment=$4""", *member
    )
    fence = (member, tuple(version))
    if cursor is not None and cursor[:2] != fence:
        return None
    page = json.loads(await _snapshot(conn, member, after=cursor[2] if cursor else 0))
    roles = page["roles"]
    more = len(roles) > 8
    if more:
        roles.pop()
    if any(len(r["sources"]) > 32 or len(r["crossings"]) > 32 or len(r["operations"]) > WINDOW for r in roles):
        raise _ExportTooLarge
    payload = json.dumps(page)
    if len(payload.encode()) > 65536:
        raise _ExportTooLarge
    return payload, (*fence, int(roles[-1]["role_id"])) if more else None


async def _private_diagnosis(conn, target, *, authenticated_scope, authorized_subject):
    """Trusted verifier supplies the fresh staff scope and exact Manage Roles subject."""
    guild, actor = authenticated_scope
    if guild != target[0] or actor <= 0 or authorized_subject != (actor, target):
        return None
    if not conn.is_in_transaction() or await conn.fetchval("SHOW transaction_isolation") != "read committed":
        return None
    if not await _lock_member(conn, _membership(target)):
        return None
    if await _needs_review(conn, target[:3]):
        return "Grant records disagree. Check the original request and current roles. Do not retry."
    operation = await conn.fetchrow(
        """SELECT action, discord_delta FROM grant_operation JOIN grant_target USING(target_id)
           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND role_id=$4 AND status='pending'""",
        *target[:4]
    )
    if not operation:
        return None
    return (
        f"Member {target[1]}, role {target[3]}. Recorded {operation['action']} "
        f"(planned change: {operation['discord_delta']}). Discord outcome unknown. "
        "Check the member's roles and audit log for staff changes before deciding. Do not retry."
    )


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
    assert not await db.fetchval("SELECT count(*) FROM grant_request WHERE request_id=$1", request)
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
            value, cursor = await _private_handoff(left, member, authenticated_scope=ONE[:2])
            assert cursor is None
            assert all(key not in value for key in ("internal-key", str(request), str(ONE[4])))
            result = json.loads(value)
            assert set(result) == {"guild_id", "member_id", "joined_at", "roles"}
            assert (result["guild_id"], result["member_id"]) == ("11", "12")
            role, = result["roles"]
            assert role == {
                "role_id": "13", "revoked": False, "retired": False,
                "sources": [{"kind": "menu", "expires_at": None}],
                "crossings": [],
                "operations": [{"kind": "menu", "action": "add", "status": "confirmed", "deadline": None}],
            }
            with pytest.raises(asyncpg.LockNotAvailableError):
                async with right.transaction():
                    await right.execute("SET LOCAL lock_timeout='100ms'")
                    assert await _erase(right, member)
        assert await _erase(right, member)
        async with left.transaction():
            assert await _private_handoff(left, member, authenticated_scope=ONE[:2]) is None


@pytest.mark.parametrize("damage", ["key", "delta", "deadline", "target", "status"])
async def test_same_count_substitution_blocks_settlement_and_private_delivery(database, damage):
    db = database
    request = uuid4()
    assert await reserve(db, ONE, request, 0, TIMER, held=False) == "reserved"
    target = ONE
    if damage == "target":
        # Both sets of role IDs still agree after a coordinated replacement.
        await db.execute("UPDATE grant_request SET role_ids='{14}' WHERE guild_id=11")
        key = await db.fetchval(
            """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
               VALUES (11,12,$1,14) RETURNING target_id""", JOIN
        )
        await db.execute("UPDATE grant_operation SET target_id=$1", key)
        target = (*ONE[:3], 14, ONE[4])
    else:
        await db.execute({
            "key": "UPDATE grant_operation SET source_key='different'",
            "delta": "UPDATE grant_operation SET discord_delta='keep'",
            "deadline": "UPDATE grant_operation SET deadline=deadline+interval '1 second'",
            "status": "UPDATE grant_operation SET status='aborted'",
        }[damage])
    assert await complete(db, request, target=target) == "review"
    assert await reserve(db, target, uuid4(), 0, MENU, held=False) == "review"
    async with db.acquire() as conn, conn.transaction():
        assert await _private_handoff(conn, _membership(ONE), authenticated_scope=ONE[:2]) is None
    assert not await sources(db, target)


async def test_seal_never_reissues_an_old_callback_or_crosses_memberships(database):
    db = database
    request = uuid4()
    assert await reserve(db, ONE, request, 0, MENU, held=False) == "reserved"
    assert await reserve(db, OTHER, request, 0, XP, held=False) == "reserved"
    assert await _seal(db, _membership(ONE)) == "busy"
    assert await complete(db, request, False) == "aborted"
    async with db.acquire() as conn, conn.transaction():
        with pytest.raises(asyncio.CancelledError):
            async with conn.transaction():
                assert await _seal_locked(conn, _membership(ONE)) == "sealed"
                raise asyncio.CancelledError
    assert await reserve(db, ONE, request, 0, MENU, held=False) == "aborted"
    assert await _seal(db, _membership(ONE)) == "sealed"
    assert await db.fetchval("SELECT count(*) FROM grant_operation") == 1
    assert await reserve(db, ONE, request, 1, XP, held=False) == "sealed"
    assert await complete(db, request) == "unchanged"
    assert await reserve(db, OTHER, request, 0, XP, held=False) == "pending"
    with pytest.raises(asyncpg.CheckViolationError):
        await db.execute("DELETE FROM grant_request WHERE guild_id=11")
    with pytest.raises(asyncpg.CheckViolationError):
        await db.execute("UPDATE grant_request SET request_id=$1 WHERE guild_id=11", uuid4())
    assert await reserve(db, ONE, uuid4(), 1, XP, held=False) == "reserved"
    assert await _erase(db, _membership(ONE))
    assert await db.fetchval("SELECT count(*) FROM grant_request") == 1
    assert await reserve(db, ONE, request, 1, MENU, held=False) == "missing"


async def test_full_window_allows_completion_but_not_overflow(database):
    db = database
    for revision in range(WINDOW):
        event = uuid4()
        assert await reserve(db, ONE, event, revision, MENU, held=False) == "reserved"
        assert await complete(db, event, False) == "aborted"
    overflow = uuid4()
    assert await reserve(db, ONE, overflow, WINDOW, MENU, held=False) == "review"
    assert await _seal(db, _membership(ONE)) == "sealed"
    assert await reserve(db, ONE, overflow, WINDOW, XP, held=False) == "sealed"
    assert await reserve(db, ONE, uuid4(), WINDOW, MENU, held=False) == "reserved"
    # A missing watermark cannot make the suffix look complete.
    await db.execute("UPDATE grant_member SET sealed_through=0 WHERE guild_id=11")
    assert await _seal(db, _membership(ONE)) == "review"
    assert await complete(db, event) == "review"


async def _audit_history(conn, enrollment):
    """Offline restore check. Still requires an independent erasure log before serving."""
    async with conn.transaction():
        if await conn.fetchval("SHOW transaction_isolation") != "read committed":
            return "blocked"
        if not await _lock_member(conn, enrollment):
            return "missing"
        member = enrollment[:3]
        if await _needs_review(conn, member):
            return "review"
        # Unique positive ordinals, count and upper bound prove contiguity.
        intact = await conn.fetchval(
            """SELECT count(r.ordinal)=m.request_count AND
                      count(r.request_id)-count(r.ordinal)=m.refused_count AND
                      coalesce(max(r.ordinal),0)=m.request_count AND
                      count(r.ordinal) FILTER (WHERE r.role_ids IS NULL)=m.sealed_through
               FROM grant_member m LEFT JOIN grant_request r USING(guild_id,member_id,joined_at)
               WHERE m.guild_id=$1 AND m.member_id=$2 AND m.joined_at=$3
               GROUP BY m.request_count,m.sealed_through,m.refused_count""",
            *member
        )
        return "intact" if intact else "review"


async def test_restored_history_requires_offline_witness_check(database):
    db = database
    member = _membership(ONE)
    async with db.acquire() as conn:
        await conn.execute(
            """INSERT INTO grant_request
               SELECT 11,12,$1,gen_random_uuid(),NULL,n,NULL
               FROM generate_series(1,10000) AS n""", JOIN
        )
        await conn.execute(
            "UPDATE grant_member SET sealed_through=10000, request_count=10000 WHERE guild_id=11"
        )
        await conn.execute("ANALYZE grant_request")
        plan_json = await conn.fetchval(
            """EXPLAIN (ANALYZE, FORMAT JSON)
               SELECT request_id FROM grant_request
               WHERE guild_id=11 AND member_id=12 AND joined_at=$1 AND role_ids IS NOT NULL
               ORDER BY ordinal""", JOIN
        )
        assert "grant_open_events" in plan_json
        assert await _audit_history(conn, member) == "intact"
        event = await conn.fetchval("SELECT request_id FROM grant_request WHERE ordinal=5000")
        assert await reserve(db, ONE, event, 0, MENU, held=False) == "sealed"
        # Restore lost one sealed receipt before trigger installation.
        async with conn.transaction():
            await conn.execute("ALTER TABLE grant_request DISABLE TRIGGER immutable_grant_event")
            await conn.execute("DELETE FROM grant_request WHERE ordinal=5000")
            await conn.execute("ALTER TABLE grant_request ENABLE TRIGGER immutable_grant_event")
        assert await _audit_history(conn, member) == "review"
        assert await _erase(conn, member)
        assert await _audit_history(conn, member) == "missing"


async def test_sealing_cannot_transfer_live_grants(database):
    db = database
    event = uuid4()
    assert await reserve(db, ONE, event, 0, XP, held=False) == "reserved"
    assert await complete(db, event) == "confirmed"
    assert await _seal(db, _membership(ONE)) == "sealed"
    with pytest.raises(asyncpg.CheckViolationError):
        await db.execute("UPDATE grant_target SET role_id=14 WHERE guild_id=11")
    with pytest.raises(asyncpg.CheckViolationError):
        await db.execute("UPDATE grant_member SET enrollment=$1 WHERE guild_id=11", uuid4())
    with pytest.raises(asyncpg.CheckViolationError):
        await db.execute(
            "UPDATE grant_source SET target_id=(SELECT target_id FROM grant_target WHERE guild_id=21)"
        )
    assert not await sources(db, OTHER)
    assert await sources(db) == {("xp", "1")}
    assert await reserve(db, ONE, uuid4(), 1, MENU, held=True) == "reserved"


@pytest.mark.parametrize("stage", ["open", "sealed", "pending"])
async def test_lost_earned_source_cannot_authorize_menu_removal(database, stage):
    db = database
    for revision, change in enumerate((XP, MENU)):
        event = uuid4()
        assert await reserve(db, ONE, event, revision, change, held=bool(revision)) == "reserved"
        assert await complete(db, event) == "confirmed"
    if stage == "sealed":
        assert await _seal(db, _membership(ONE)) == "sealed"
    release = ("release", "menu", "1")
    event = uuid4()
    if stage == "pending":
        assert await reserve(db, ONE, event, 2, release, held=True) == "reserved"
        assert await delta(db, event) == "keep"
    await db.execute("DELETE FROM grant_source WHERE kind='xp'")
    assert await reserve(db, ONE, event, 2, release, held=True) == "review"
    assert await complete(db, event) == "review"
    assert await _seal(db, _membership(ONE)) == "review"
    async with db.acquire() as conn, conn.transaction():
        assert await retire(conn, ONE) == "review"
        assert await _private_handoff(conn, _membership(ONE), authenticated_scope=ONE[:2]) is None
    assert await sources(db) == {("menu", "1")}


@pytest.mark.parametrize("change", ["erasure", "settlement", "reservation", "retirement", "crossing", "none"])
async def test_export_pages_refuse_stale_queue_work(database, change):
    db = database
    member = _membership(ONE)
    await db.executemany(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           VALUES ($1,$2,$3,$4)""", [(*ONE[:3], role) for role in range(14, 23)]
    )
    event = uuid4()
    if change == "settlement":
        assert await reserve(db, ONE, event, 0, MENU, held=False) == "reserved"
    async with db.acquire() as conn, conn.transaction():
        first, cursor = await _private_handoff(conn, member, authenticated_scope=ONE[:2])
        assert [r["role_id"] for r in json.loads(first)["roles"]] == list(map(str, range(13, 21)))
        assert cursor and str(ONE[4]) not in first
    if change == "erasure":
        assert await _erase(db, member)
        fresh = (*member[:3], uuid4())
        await db.execute("INSERT INTO grant_member VALUES ($1,$2,$3,$4)", *fresh)
        async with db.acquire() as conn, conn.transaction():
            assert await _private_handoff(conn, fresh, authenticated_scope=ONE[:2], cursor=cursor) is None
    elif change == "settlement":
        assert await complete(db, event) == "confirmed"
    elif change == "crossing":
        assert await _commit_crossing(db, _earned_candidate())
    elif change == "reservation":
        assert await reserve(db, ONE, event, 0, XP, held=False) == "reserved"
    elif change == "retirement":
        async with db.acquire() as conn:
            assert await retire(conn, ONE) == "retired"
    async with db.acquire() as conn, conn.transaction():
        assert await _private_handoff(conn, member, authenticated_scope=OTHER[:2], cursor=cursor) is None
        page = await _private_handoff(conn, member, authenticated_scope=ONE[:2], cursor=cursor)
        if change == "none":
            last, end = page
            assert end is None
            assert [r["role_id"] for r in json.loads(last)["roles"]] == ["21", "22"]
        else:
            assert page is None


async def test_pending_staff_diagnosis_rechecks_exact_subject_and_actor(database):
    db = database
    event = uuid4()
    assert await reserve(db, ONE, event, 0, ("add", "menu", "secret"), held=False) == "reserved"
    async with db.acquire() as conn, conn.transaction():
        for scope, grant in [((11, 42), None), ((21, 42), (42, ONE)),
                             ((11, 43), (42, ONE)), ((11, 42), (42, OTHER))]:
            assert await _private_diagnosis(
                conn, ONE, authenticated_scope=scope, authorized_subject=grant
            ) is None
        value = await _private_diagnosis(
            conn, ONE, authenticated_scope=(11, 42), authorized_subject=(42, ONE)
        )
        assert "Member 12, role 13" in value and "Do not retry" in value
        assert all(key not in value for key in ("secret", str(event), str(ONE[4])))
    assert await _erase(db, _membership(ONE))
    async with db.acquire() as conn, conn.transaction():
        assert await _private_diagnosis(
            conn, ONE, authenticated_scope=(11, 42), authorized_subject=(42, ONE)
        ) is None


async def test_malformed_expiry_is_never_an_early_release(database):
    event = uuid4()
    assert await reserve(database, ONE, event, 0, TIMER, held=False) == "reserved"
    assert await complete(database, event) == "confirmed"
    for damage in (("expire", "timer", "1", None), ("grant", "menu", "1")):
        bad = uuid4()
        assert await reserve(database, ONE, bad, 1, damage, held=True) == "blocked"
        assert await reserve(database, ONE, bad, 1, END, held=True) == "sealed"
    assert await sources(database) == {("timer", "1")}


async def test_uncertain_evidence_cannot_be_coerced_to_a_boolean(database):
    db = database
    event = uuid4()
    for unknown in (None, 0, "unknown"):
        bad = uuid4()
        assert await reserve(db, ONE, bad, 0, REVOKE, held=unknown) == "blocked"
        assert await reserve(db, ONE, bad, 0, MENU, held=False) == "sealed"
    assert await reserve(db, ONE, event, 0, MENU, held=False) == "reserved"
    for unknown in (None, 0, "unknown"):
        assert await complete(db, event, unknown) == "blocked"
        assert await reserve(db, ONE, event, 0, MENU, held=False) == "pending"
        assert not await sources(db)
    assert await complete(db, event) == "confirmed"


class _CancelAfterStatement:
    """Let PostgreSQL finish statement N, then lose the handler before its next await."""

    def __init__(self, conn, stop):
        self.conn = conn
        self.stop = stop
        self.count = 0

    def __getattr__(self, name):
        method = getattr(self.conn, name)
        if name not in ("fetch", "fetchval", "fetchrow", "execute"):
            return method

        async def run(*args, **kwargs):
            result = await method(*args, **kwargs)
            self.count += 1
            if self.count == self.stop:
                raise asyncio.CancelledError
            return result
        return run


async def test_cancellation_after_each_statement_in_reserve_finish_and_seal(database):
    db = database
    event = uuid4()
    member = _membership(ONE)
    async with db.acquire() as conn:
        for phase in ("reserve", "finish", "seal"):
            for stop in range(1, 40):
                probe = _CancelAfterStatement(conn, stop)
                try:
                    async with conn.transaction():
                        if phase == "reserve":
                            result = await _reserve(probe, ONE, event, 0, MENU, held=False)
                            assert result == "reserved"
                        elif phase == "finish":
                            assert await finish(probe, ONE, event, True) == "confirmed"
                        else:
                            assert await _seal_locked(probe, member) == "sealed"
                except asyncio.CancelledError:
                    assert probe.count == stop
                    # A different connection must see the precise previous phase.
                    assert await db.fetchval("SELECT count(*) FROM grant_request") == int(phase != "reserve")
                    assert await db.fetchval("SELECT status FROM grant_operation") == {
                        "reserve": None, "finish": "pending", "seal": "confirmed"
                    }[phase]
                    assert bool(await sources(db)) == (phase == "seal")
                    continue
                assert stop == probe.count + 1 and probe.count > 1
                break
            else:
                pytest.fail("No complete attempt within statement budget")
    assert await reserve(db, ONE, event, 1, MENU, held=True) == "sealed"


async def test_conflicting_completions_only_advance_once(database):
    event = uuid4()
    assert await reserve(database, ONE, event, 0, XP, held=False) == "reserved"
    outcomes = await asyncio.gather(complete(database, event, True), complete(database, event, False))
    assert outcomes in (["confirmed", "unchanged"], ["unchanged", "aborted"])
    assert await database.fetchval("SELECT revision FROM grant_target WHERE guild_id=11") == 1
    assert bool(await sources(database)) == ("confirmed" in outcomes)


async def test_export_overflow_refuses_partial_results(database):
    db = database
    for revision in range(33):
        if revision == WINDOW:
            assert await _seal(db, _membership(ONE)) == "sealed"
        event = uuid4()
        assert await reserve(
            db, ONE, event, revision, ("add", "menu", str(revision)), held=bool(revision)
        ) == "reserved"
        assert await complete(db, event) == "confirmed"
    async with db.acquire() as conn, conn.transaction():
        with pytest.raises(_ExportTooLarge):
            await _private_handoff(conn, _membership(ONE), authenticated_scope=ONE[:2])


async def test_noop_event_cannot_be_rewritten_after_compaction(database):
    event = uuid4()
    member = _membership(ONE)
    assert await reserve(database, ONE, event, 0, ("release", "menu", "1"), held=False) == "unchanged"
    assert await _seal(database, member) == "sealed"
    assert await reserve(database, ONE, event, 0, XP, held=False) == "sealed"
    async with database.acquire() as conn:
        assert await _audit_history(conn, member) == "intact"
    assert not await sources(database)
    assert await _erase(database, member)
    assert not await database.fetchval("SELECT count(*) FROM grant_request")


async def test_sealed_moderation_fence_survives_target_cleanup(database):
    event = uuid4()
    member = _membership(ONE)
    assert await reserve(database, ONE, event, 0, REVOKE, held=False) == "reserved"
    assert await complete(database, event) == "confirmed"
    assert await _seal(database, member) == "sealed"
    with pytest.raises(asyncpg.CheckViolationError):
        await database.execute("DELETE FROM grant_target WHERE guild_id=11")
    assert await reserve(database, ONE, uuid4(), 1, XP, held=False) == "blocked"
    assert await _erase(database, member)
    assert not await database.fetchval("SELECT count(*) FROM grant_target WHERE guild_id=11")


async def test_bad_input_cannot_replace_or_poison_another_intake(database):
    db = database
    event = uuid4()
    bad = ("expire", "timer", "1", None)
    stale = (*ONE[:4], uuid4())
    assert await reserve(db, stale, event, 0, bad, held=True) == "missing"
    for invalid_id in (None, UUID(int=0), str(event)):
        assert await reserve(db, ONE, invalid_id, 0, XP, held=False) == "blocked"
    async with db.acquire() as conn:
        for second in (OTHER, stale, (*ONE[:3], 14, None), (11, 12, None, 14, ONE[4])):
            steps = [(ONE, 0, MENU, False, False), (second, 0, bad, True, False)]
            assert await _batch(conn, event, steps) == "blocked"
    assert not await db.fetchval("SELECT count(*) FROM grant_request")
    assert await reserve(db, ONE, event, 0, MENU, held=False) == "reserved"
    assert await reserve(db, ONE, event, 0, bad, held=True) == "blocked"
    assert await reserve(db, ONE, event, 0, MENU, held=False) == "pending"
    assert await complete(db, event) == "confirmed"
    assert not await db.fetchval("SELECT sum(refused_count) FROM grant_member")
    assert await reserve(db, OTHER, event, 0, bad, held=True) == "blocked"
    assert await reserve(db, OTHER, event, 0, XP, held=False) == "sealed"
    assert await reserve(db, OTHER, uuid4(), 0, XP, held=False) == "reserved"


async def test_quarantined_intake_stays_refused_after_repair(database):
    db = database
    original, event = uuid4(), uuid4()
    assert await reserve(db, ONE, original, 0, XP, held=False) == "reserved"
    assert await complete(db, original) == "confirmed"
    row = await db.fetchrow("DELETE FROM grant_source RETURNING *")
    for _ in range(2):
        assert await reserve(db, ONE, event, 1, MENU, held=True) == "review"
    await db.execute("INSERT INTO grant_source VALUES ($1,$2,$3,$4)", *row)
    assert await _seal(db, _membership(ONE)) == "sealed"
    assert await reserve(db, ONE, event, 1, MENU, held=True) == "sealed"
    assert await db.fetchval("SELECT refused_count FROM grant_member WHERE guild_id=11") == 1
    async with db.acquire() as conn:
        assert await _audit_history(conn, _membership(ONE)) == "intact"
    assert await sources(db) == {("xp", "1")}
    assert await reserve(db, ONE, uuid4(), 1, MENU, held=True) == "reserved"


async def test_bad_input_racing_valid_intake_cannot_hide_a_receipt(database):
    db = database
    event = uuid4()
    bad, valid = await asyncio.gather(
        reserve(db, ONE, event, 0, REVOKE, held=None),
        reserve(db, ONE, event, 0, XP, held=False),
    )
    assert bad == "blocked"
    assert valid in {"reserved", "sealed"}
    expected = "pending" if valid == "reserved" else "sealed"
    assert await reserve(db, ONE, event, 0, XP, held=False) == expected
    assert await db.fetchval("SELECT count(*) FROM grant_request") == 1
    assert await db.fetchval("SELECT count(*) FROM grant_operation") == int(valid == "reserved")
    async with db.acquire() as conn:
        assert await _audit_history(conn, _membership(ONE)) == "intact"


async def test_invalid_role_does_not_release_a_verified_event_id(database):
    db = database
    bad_roles = (0, -1, True, None, "13", 2**63)
    for role in bad_roles:
        event = uuid4()
        malformed = (*ONE[:3], role, ONE[4])
        assert await reserve(db, malformed, event, 0, MENU, held=False) == "blocked"
        assert await reserve(db, ONE, event, 0, MENU, held=False) == "sealed"
    assert not await db.fetchval("SELECT count(*) FROM grant_operation")
    assert await db.fetchval("SELECT refused_count FROM grant_member WHERE guild_id=11") == len(bad_roles)
    assert await reserve(db, ONE, uuid4(), 0, MENU, held=False) == "reserved"


async def _reconcile_delivery(db, event, intent, verify):
    """Only independent, operation-specific proof can resolve a lost acknowledgement.

    verify is a trusted synthetic witness, consulted after the guard. It must
    independently attest successful delivery and a fresh Discord observation.
    An uncorrelated observation, a KEEP or a negative result stays pending.
    """
    if not isinstance(intent, Intent) or not isinstance(event, UUID) or not event.int:
        return "review"
    role = intent.target
    target = (role.guild_id, role.member_id, role.joined_at, role.role_id, intent.enrollment)
    async with db.acquire() as conn, conn.transaction(isolation="read_committed"):
        if not await _lock_member(conn, _membership(target)):
            return "missing"
        if await _needs_review(conn, target[:3]):
            return "review"
        row = await _lock(conn, target)
        if row is None or row["retired"] or row["revision"] != intent.expected_revision:
            return "review"
        operation = await conn.fetchrow(
            """SELECT discord_delta FROM grant_operation
               WHERE target_id=$1 AND request_id=$2 AND producer IS NULL AND status='pending' FOR UPDATE""",
            row["target_id"], event
        )
        if operation is None or operation["discord_delta"] == Delta.KEEP.value:
            return "review"
        change = Delta(operation["discord_delta"])
        # Replay comparison never creates a new reservation or sends to Discord.
        step = _wire(Evidence(event, intent, 1, SYSTEM, 77), False)
        if await store._step(conn, event, step, None, replay=True, clock=None) != "pending":
            return "review"
        proof = await verify()
        if type(proof) is not tuple or len(proof) != 6:
            return "review"
        op, instruction, delivered, fresh, generation, held = proof
        if (
            op != event or instruction != intent or delivered is not change
            or fresh != role or generation != intent.enrollment
            or held is not (change is Delta.ADD)
        ):
            return "review"
        return await finish(conn, target, event, True)


async def test_reconcile_requires_independent_proof_and_fences_old_add(database):
    db = database
    add, revoke = uuid4(), uuid4()
    grant = _intent((ONE, 0, XP, False, False))
    other = _intent((ONE, 0, MENU, False, False))
    remove = _intent((ONE, 1, REVOKE, True, False))
    assert await reserve(db, ONE, add, 0, XP, held=False) == "reserved"

    async def verify():
        return witness

    exact = (add, grant, Delta.ADD, grant.target, ONE[4], True)
    for witness in (
        None,
        (grant.target, ONE[4], True),
        (uuid4(), *exact[1:]),
        (add, other, *exact[2:]),
        (add, grant, Delta.REMOVE, *exact[3:]),
        (*exact[:3], Target(*OTHER[:4]), ONE[4], True),
        (*exact[:3], Target(11, 12, JOIN + timedelta(microseconds=1), 13), ONE[4], True),
        (*exact[:3], Target(11, 12, JOIN, 14), ONE[4], True),
        (*exact[:4], uuid4(), True),
        (*exact[:5], 1),
        (*exact[:5], False),
    ):
        assert await _reconcile_delivery(db, add, grant, verify) == "review"
    assert not await sources(db)
    witness = (add, other, *exact[2:])
    assert await _reconcile_delivery(db, add, other, verify) == "review"
    witness = exact
    results = await asyncio.gather(*(_reconcile_delivery(db, add, grant, verify) for _ in range(2)))
    assert sorted(results) == ["confirmed", "review"]
    assert await sources(db) == {("xp", "1")}
    assert await reserve(db, ONE, revoke, 1, REVOKE, held=True) == "reserved"
    assert await _reconcile_delivery(db, revoke, remove, verify) == "review"
    assert await sources(db) == {("xp", "1")}
    witness = (revoke, remove, Delta.REMOVE, remove.target, ONE[4], False)
    assert await _reconcile_delivery(db, revoke, remove, verify) == "confirmed"
    witness = exact
    assert await _reconcile_delivery(db, add, grant, verify) == "review"
    assert not await sources(db)
    assert await reserve(db, ONE, uuid4(), 2, XP, held=False) == "blocked"


async def test_reconcile_old_proof_cannot_settle_same_event_after_erasure(database):
    db = database
    event = uuid4()
    grant = _intent((ONE, 0, XP, False, False))

    async def old_proof():
        return event, grant, Delta.ADD, grant.target, ONE[4], True

    assert await reserve(db, ONE, event, 0, XP, held=False) == "reserved"
    assert await _erase(db, _membership(ONE))
    fresh = (*ONE[:4], uuid4())
    await db.execute("INSERT INTO grant_member VALUES ($1,$2,$3,$4)", *_membership(fresh))
    await db.execute(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           VALUES ($1,$2,$3,$4)""", *fresh[:4]
    )
    assert await reserve(db, fresh, event, 0, XP, held=False) == "reserved"
    current = _intent((fresh, 0, XP, False, False))
    assert await _reconcile_delivery(db, event, grant, old_proof) == "missing"
    assert await _reconcile_delivery(db, event, current, old_proof) == "review"
    assert await reserve(db, fresh, event, 0, XP, held=False) == "pending"
    assert not await sources(db, fresh)


@pytest.mark.parametrize("sealed", [False, True])
@pytest.mark.parametrize("damage", ["revoked=false", "revision=0", "retired=true"])
async def test_moderation_state_drift_quarantines_even_empty_sources(database, sealed, damage):
    db = database
    event = uuid4()
    assert await reserve(db, ONE, event, 0, REVOKE, held=False) == "reserved"
    assert await complete(db, event) == "confirmed"
    if sealed:
        assert await _seal(db, _membership(ONE)) == "sealed"
    await db.execute(f"UPDATE grant_target SET {damage} WHERE guild_id=11")
    assert await reserve(db, ONE, uuid4(), 1, MENU, held=False) == "review"
    assert await _seal(db, _membership(ONE)) == "review"
    assert await reserve(db, OTHER, uuid4(), 0, XP, held=False) == "reserved"


async def test_expiry_requires_exact_schedule_generation_and_independent_clock(database):
    db = database
    event = uuid4()
    for clock in (JOIN - timedelta(seconds=1), DUE, None, JOIN.replace(tzinfo=None)):
        assert await reserve(db, ONE, uuid4(), 0, TIMER, held=False, clock=clock) == "blocked"
    stale = ("add", "timer", "1", JOIN)
    assert await reserve(db, ONE, uuid4(), 0, stale, held=False) == "blocked"
    assert await reserve(db, ONE, event, 0, TIMER, held=False) == "reserved"
    assert await complete(db, event) == "confirmed"
    expiry = ("expire", "timer", "1", DUE)
    tick = timedelta(microseconds=1)
    async with db.acquire() as conn:
        for clock in (None, DUE.replace(tzinfo=None), DUE - tick):
            attempt = uuid4()
            step = (ONE, 1, expiry, True, False)
            assert await _batch(conn, attempt, [step], clock=clock) == "blocked"
            assert await _batch(conn, attempt, [step], clock=DUE) == "sealed"
        substituted = (*expiry[:3], DUE + tick)
        step = (ONE, 1, substituted, True, False)
        assert await _batch(conn, uuid4(), [step], clock=DUE + tick) == "blocked"
    assert await sources(db) == {("timer", "1")}
    assert await _erase(db, _membership(ONE))
    new = (*ONE[:4], uuid4())
    await db.execute("INSERT INTO grant_member VALUES ($1,$2,$3,$4)", *_membership(new))
    await db.execute(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           VALUES ($1,$2,$3,$4)""", *new[:4]
    )
    assert await reserve(db, new, event, 0, TIMER, held=False) == "reserved"
    assert await complete(db, event, target=new) == "confirmed"
    assert await reserve(db, ONE, uuid4(), 1, expiry, held=True) == "missing"
    assert await sources(db, new) == {("timer", "1")}


class _Ledger(GrantLedgerStore):
    """Policy-only events use a synthetic witness. Linked posts require MenuLedger."""

    async def guard(self, conn, producers):
        return True


class _Discord:
    def __init__(self):
        self.held = set()
        self.sent = []
        self.authorized = True
        self.fault = None

    async def observe(self, original):
        return Observation(original, self.authorized, original.intent.target.role_id in self.held)

    async def apply(self, original, change):
        role = original.intent.target.role_id
        self.sent.append((role, change))
        if change is Delta.ADD:
            self.held.add(role)
        else:
            assert change is Delta.REMOVE
            self.held.remove(role)
        if self.fault:
            return await self.fault()
        return True


def _producer(change, revision, authority, *, event=None, target=ONE, exclusive=False):
    intent = _intent((target, revision, change, False, exclusive))
    return Evidence(event or uuid4(), intent, 1, authority, target[1] if authority is HOLDER else 77)


async def _run(db, remote, *items, at=JOIN):
    return await coordinate_grants(items, _Ledger(db), remote, clock=lambda: at)


@pytest.mark.parametrize("kind", list(Kind))
async def test_coordinator_overlap_revocation_restore_and_replay(database, kind):
    db, remote = database, _Discord()
    claim = TIMER if kind is Kind.TIMER else ("add", kind.value, "2")
    owner = HOLDER if kind in (Kind.MENU,Kind.REACTION) else STAFF if kind in (Kind.STAFF,Kind.TIMER) else SYSTEM
    first = _producer(MENU, 0, HOLDER)
    second = _producer(claim, 1, owner)
    assert await _run(db, remote, first) == "confirmed"
    assert await _run(db, remote, second) == "confirmed"
    assert await _run(db, remote, second) == "confirmed"
    assert await sources(db) == {MENU[1:3], claim[1:3]}
    leave = ("release", "menu", "1")
    assert await _run(db, remote, _producer(leave, 2, HOLDER, exclusive=True)) == "blocked"
    assert await _run(db, remote, _producer(leave, 2, HOLDER)) == "confirmed"
    assert remote.sent == [(13, Delta.ADD)]
    assert await sources(db) == {claim[1:3]}
    assert await _run(db, remote, _producer(REVOKE, 3, STAFF)) == "confirmed"
    assert await _run(db, remote, _producer(claim, 4, owner)) == "blocked"
    assert await _run(db, remote, first) == "confirmed"  # historical receipt only
    assert not remote.held and not await sources(db)
    assert await _run(db, remote, _producer(RESTORE, 4, STAFF)) == "confirmed"
    assert await sources(db) == {("staff", "1")}
    assert remote.sent == [(13, Delta.ADD), (13, Delta.REMOVE), (13, Delta.ADD)]


async def test_coordinator_denied_input_and_due_timer_keep_earned_access(database):
    db, remote = database, _Discord()
    denied = _producer(XP, 0, SYSTEM)
    remote.authorized = False
    assert await _run(db, remote, denied) == "blocked"
    remote.authorized = True
    assert await _run(db, remote, denied) == "sealed"
    assert await _run(db, remote, _producer(TIMER, 0, STAFF)) == "confirmed"
    assert await _run(db, remote, _producer(XP, 1, SYSTEM)) == "confirmed"
    expire = ("expire", "timer", "1", DUE)
    early = _producer(expire, 2, SYSTEM)
    assert await _run(db, remote, early) == "blocked"
    assert await _run(db, remote, early, at=DUE) == "sealed"
    assert await _run(db, remote, _producer(expire, 2, SYSTEM), at=DUE) == "confirmed"
    assert await sources(db) == {("xp", "1")}
    assert remote.sent == [(13, Delta.ADD)]


@pytest.mark.parametrize("fault", ["ok", "lost", "cancel", "permission", "tamper", "rejoin"])
async def test_coordinator_exclusive_interruption_never_reissues_or_undoes(database, fault):
    db, remote = database, _Discord()
    other = (*ONE[:3], 14, ONE[4])
    await db.execute(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           VALUES ($1,$2,$3,$4)""", *other[:4]
    )
    assert await _run(db, remote, _producer(MENU, 0, HOLDER)) == "confirmed"
    event = uuid4()
    remove = _producer(("release", "menu", "1"), 1, HOLDER, event=event, exclusive=True)
    add = _producer(MENU, 0, HOLDER, event=event, target=other)

    async def after_add():
        remote.fault = None
        if fault == "cancel":
            raise asyncio.CancelledError
        if fault == "permission":
            remote.authorized = False
        if fault == "tamper":
            await db.execute("UPDATE grant_operation SET producer='[]' WHERE request_id=$1", event)
        if fault == "rejoin":
            assert await _erase(db, _membership(ONE))
        return fault != "lost"

    remote.fault = after_add
    if fault == "cancel":
        with pytest.raises(asyncio.CancelledError):
            await _run(db, remote, remove, add)
    else:
        status = await _run(db, remote, remove, add)
        assert status == ("confirmed" if fault == "ok" else "review")
    remote.authorized = True
    replay = await _run(db, remote, add, remove)
    assert replay == {"ok": "confirmed", "rejoin": "missing", "tamper": "review"}.get(fault, "pending")
    assert remote.sent[:2] == [(13, Delta.ADD), (14, Delta.ADD)]
    if fault == "ok":
        assert remote.sent[2:] == [(13, Delta.REMOVE)]
        assert await sources(db, other) == {("menu", "1")}
        assert not await sources(db)
    else:
        assert len(remote.sent) == 2
        if fault != "rejoin":
            assert await sources(db) == {("menu", "1")}
            assert not await sources(db, other)


@pytest.mark.parametrize("lost", [True, False])
async def test_producer_replay_needs_principal_and_source_revision(database, lost):
    from dataclasses import replace
    db, remote = database, _Discord()
    item = _producer(XP, 0, SYSTEM)

    async def lose_reply():
        return False

    if lost:
        remote.fault = lose_reply
    assert await _run(db, remote, item) == ("review" if lost else "confirmed")
    for changed in (replace(item, actor_id=78), replace(item, config_revision=2)):
        assert await _run(db, remote, changed) == "mismatch"
    assert remote.sent == [(13, Delta.ADD)]
    if lost:
        async def unbound():
            return item.event, item.intent, Delta.ADD, item.intent.target, ONE[4], True
        assert await _reconcile_delivery(db, item.event, item.intent, unbound) == "review"
        assert await complete(db, item.event) == "unchanged"
        assert not await sources(db)


async def test_coordinator_erasure_during_last_read_prevents_write(database):
    class EraseOnRefresh(_Discord):
        calls = 0

        async def observe(self, original):
            self.calls += 1
            if self.calls == 2:
                assert await _erase(database, _membership(ONE))
            return await super().observe(original)

    remote = EraseOnRefresh()
    assert await _run(database, remote, _producer(XP, 0, SYSTEM)) == "review"
    assert not remote.sent


@pytest.mark.parametrize("damage", ["none", "partial", "actor", "rejoin", "revoked", "delivery"])
async def test_recover_lost_batch_with_independent_proof_only(database, damage):
    from dataclasses import replace
    from services.role_grant_recovery import DeliveryProof, _recover_bound

    db, remote = database, _Discord()
    other = (*ONE[:3], 14, ONE[4])
    await db.execute(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           VALUES ($1,$2,$3,$4)""", *other[:4]
    )
    assert await _run(db, remote, _producer(("add", "rule", "1"), 0, SYSTEM)) == "confirmed"
    event = uuid4()
    remove = _producer(("release", "rule", "1"), 1, SYSTEM, event=event)
    add = _producer(("add", "rule", "1"), 0, SYSTEM, event=event, target=other)
    ticket = Reservation((remove, add), (Delta.REMOVE, Delta.ADD))

    async def lose_last_reply():
        return len(remote.sent) < 3

    remote.fault = lose_last_reply
    assert await _run(db, remote, remove, add) == "review"
    writes = [(13, Delta.ADD), (14, Delta.ADD), (13, Delta.REMOVE)]
    assert remote.sent == writes
    assert await _run(db, remote, remove, add) == "pending"

    async def verify():
        if damage == "rejoin":
            assert await _erase(db, _membership(ONE))
        if damage == "revoked":
            remote.authorized = False
        if damage == "delivery":
            remote.held.clear()
        witness = replace(remove, actor_id=78) if damage == "actor" else remove
        proofs = (DeliveryProof(witness, Delta.REMOVE), DeliveryProof(add, Delta.ADD))
        return proofs[:1] if damage == "partial" else proofs

    async def recover():
        return await _recover_bound(ticket, _Ledger(db), remote, verify, clock=lambda: JOIN)

    assert await recover() == ("confirmed" if damage == "none" else "review")
    if damage == "none":
        assert await recover() == "review"
        assert await _run(db, remote, remove, add) == "confirmed"
        assert await sources(db, other) == {("rule", "1")}
        assert not await sources(db)
    elif damage != "rejoin":
        assert await sources(db) == {("rule", "1")}
        assert not await sources(db, other)
        assert await _Ledger(db).pending(ticket)
    assert remote.sent == writes


@pytest.mark.parametrize("change", ["expired", "renewed", "erased", "denied", "earned"])
async def test_expiry_adapter_rechecks_after_wait_and_never_redispatches(database, change):
    from services.role_timer_grants import TimerExpiry, expire_timer

    db, remote = database, _Discord()
    assert await _run(db, remote, _producer(TIMER, 0, STAFF)) == "confirmed"
    if change == "earned":
        assert await _run(db, remote, _producer(XP, 1, SYSTEM)) == "confirmed"
    if change == "renewed":
        later = (*TIMER[:3], DUE + timedelta(hours=1))
        assert await _run(db, remote, _producer(later, 1, STAFF)) == "confirmed"
    task = TimerExpiry(
        uuid4(), Target(*ONE[:4]), ONE[4], 2 if change == "earned" else 1,
        Source(Kind.TIMER, "1"), DUE, 1, 77
    )
    reads = 0

    async def current(target, source):
        nonlocal reads
        reads += 1
        if reads == 2:
            if change == "denied":
                remote.authorized = False
            if change == "erased":
                assert await _erase(db, _membership(ONE))
        # Deliberately stale on renewal. Storage must still refuse it.
        return task

    ledger = _Ledger(db)
    result = await expire_timer(task, ledger, remote, read_current=current, clock=lambda: DUE)
    if change in {"expired", "earned"}:
        assert result == "confirmed"
        assert await sources(db) == ({("xp", "1")} if change == "earned" else set())

        async def gone(target, source):
            return None

        assert await expire_timer(task, ledger, remote, read_current=gone, clock=lambda: DUE) == "blocked"
    elif change == "renewed":
        assert result == "blocked"
        assert await sources(db) == {("timer", "1")}
    else:
        assert result == "review"
    assert remote.sent == [(13, Delta.ADD)] + ([(13, Delta.REMOVE)] if change == "expired" else [])


class _MenuPort(_Discord):
    def __init__(self, db):
        super().__init__()
        self.db = db

    async def observe(self, original):
        # Never settle through the generic changed-role reader.
        return None

    async def lock_post(self, conn, original):
        return conn.is_in_transaction() and original.selection == self.selection

    def bind(self, original):
        from services.role_grant_ledger import MenuLedger

        return MenuLedger(self.db, original, self.lock_post)

    async def read(self, event):
        from services.role_menu_grants import MenuRead

        if event != self.selection.event:
            return None
        options = {s.target.role_id for s in self.selection.options}
        return MenuRead(self.selection, frozenset(self.held & options), self.authorized)

    async def close(self, original, outcome):
        return await self.bind(original).close(outcome)


async def _menu_read(db, port, key, revision, owners, choose, *, event=None):
    from services.role_menu_grants import MenuSelection

    first = Snapshot(Target(*ONE[:4]), revision, frozenset(Source(Kind.MENU, k) for k in owners))
    sibling = Snapshot(Target(*ONE[:3], 14), 0, frozenset())
    port.selection = MenuSelection(
        event or uuid4(), ONE[4], ONE[1], Source(Kind.MENU, key), 1,
        301, 400 + int(key), False, (first, sibling), frozenset({13} if choose else ()), style="dropdown"
    )
    return await port.read(port.selection.event)


async def _menu_port(db):
    await db.execute("""
        CREATE TABLE role_menus (
            menu_id bigint PRIMARY KEY, guild_id bigint, channel_id bigint, message_id bigint,
            mode text, max_roles int, style text DEFAULT 'dropdown'
        );
        CREATE TABLE role_menu_options (
            menu_id bigint REFERENCES role_menus, role_id bigint, position int
        );
        INSERT INTO role_menus (menu_id,guild_id,channel_id,message_id,mode,max_roles) VALUES (1,11,301,401,'normal',0), (2,11,301,402,'normal',0);
        INSERT INTO role_menu_options VALUES (1,13,1),(1,14,2),(2,13,1),(2,14,2);
    """)
    await db.execute(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           VALUES ($1,$2,$3,14)""", *ONE[:3]
    )
    return _MenuPort(db)


@pytest.mark.parametrize("departures", [("1", "2"), ("2", "1")])
async def test_two_linked_menu_posts_overlap_and_leave_in_either_order(database, departures):
    from services.role_menu_grants import submit_menu

    db = database
    port = await _menu_port(db)
    owners = set()
    for revision, key in enumerate(("1", "2", *departures)):
        original = await _menu_read(db, port, key, revision, owners, key not in owners)
        assert await submit_menu(original, port) == "confirmed"
        owners.symmetric_difference_update({key})
        assert await sources(db) == {("menu", k) for k in owners}
        assert port.held == ({13} if owners else set())
        assert await submit_menu(original, port) == "blocked"
    assert port.sent == [(13, Delta.ADD), (13, Delta.REMOVE)]


@pytest.mark.parametrize("stage", ["before", "after", "lost", "noop", "denied"])
async def test_unchanged_menu_option_is_part_of_the_database_boundary(database, stage):
    from dataclasses import replace
    from services.role_menu_grants import submit_menu

    db = database
    port = await _menu_port(db)
    other = (*ONE[:3], 14, ONE[4])
    original = await _menu_read(db, port, "1", 0, (), stage != "noop")
    if stage == "denied":
        original = replace(original, authorized=False)
    if stage == "before":
        async with db.acquire() as conn:
            await retire(conn, other)

    async def interrupt():
        if stage == "after":
            async with db.acquire() as conn:
                await retire(conn, other)
        return stage != "lost"

    port.fault = interrupt
    expected = {"before": "blocked", "after": "review", "lost": "review",
                "noop": "unchanged", "denied": "blocked"}[stage]
    assert await submit_menu(original, port) == expected
    assert not await sources(db)
    # A corrected selection or a different linked message cannot reuse intake.
    selection = replace(original.selection, message_id=999 if stage == 'lost' else 401, chosen=frozenset({13}))
    port.selection = selection
    port.held.clear()
    changed = await port.read(selection.event)
    result = await submit_menu(changed, port)
    if stage == "lost":
        assert result == "blocked"
    elif stage in ("denied", "noop"):
        assert result == "sealed"
    else:
        assert result == "blocked"
    assert port.sent == ([(13, Delta.ADD)] if stage in ("after", "lost") else [])
    assert not await sources(db)


async def test_malformed_menu_scope_cannot_consume_someone_elses_event(database):
    from dataclasses import replace
    from services.role_menu_grants import submit_menu

    port = await _menu_port(database)
    original = await _menu_read(database, port, "1", 0, (), True)
    menu = original.selection
    a, b = menu.options
    for changes in (
        dict(options=()), dict(options=(a, replace(b, target=None))),
        dict(actor_id=17), dict(event=None), dict(enrollment=None),
        dict(options=(a, replace(b, target=Target(*OTHER[:4])))),
        dict(options=(a, replace(b, target=replace(b.target, joined_at=DUE)))),
    ):
        bad = replace(original, selection=replace(menu, **changes))
        assert await submit_menu(bad, port) == "blocked"
    assert not await database.fetchval("SELECT count(*) FROM grant_request")
    assert await submit_menu(original, port) == "confirmed"


@pytest.mark.parametrize("damage", ["none", "moved", "sibling", "authority", "retired"])
async def test_lost_menu_response_recovery_checks_whole_post(database, damage):
    from dataclasses import replace
    from services.role_grant_recovery import DeliveryProof
    from services.role_menu_grants import recover_menu, submit_menu

    port = await _menu_port(database)
    original = await _menu_read(database, port, "1", 0, (), True)
    menu = original.selection

    async def lost():
        return False

    port.fault = lost
    assert await submit_menu(original, port) == "review"
    item = _producer(MENU, 0, HOLDER, event=menu.event)
    ticket = Reservation((item,), (Delta.ADD,))

    async def verify():
        return (DeliveryProof(item, Delta.ADD),)

    if damage == "moved":
        port.selection = replace(menu, message_id=999)
    if damage == "sibling":
        port.held.add(14)
    if damage == "authority":
        port.authorized = False
    if damage == "retired":
        async with database.acquire() as conn:
            await retire(conn, (*ONE[:3], 14, ONE[4]))
    result = await recover_menu(original, ticket, port, verify)
    assert result == ("confirmed" if damage == "none" else "review")
    assert await sources(database) == ({("menu", "1")} if damage == "none" else set())
    assert port.sent == [(13, Delta.ADD)]


async def test_retired_sibling_prevents_false_unchanged_response(database):
    from services.role_menu_grants import submit_menu

    port = await _menu_port(database)
    original = await _menu_read(database, port, "1", 0, (), False)
    async with database.acquire() as conn:
        assert await retire(conn, (*ONE[:3], 14, ONE[4])) == "retired"
    assert await submit_menu(original, port) == "review"
    assert await submit_menu(original, port) == "sealed"
    assert not port.sent


@pytest.mark.parametrize("bad", [(1,), (None,), (), (True, False), [False]])
async def test_bad_observations_seal_authenticated_events(database, bad):
    crossing = _earned_candidate()
    ledger = await _earned_ledger(database, crossing)
    p = crossing.evidence()
    assert await ledger.reserve((p,), bad, JOIN) == "blocked"
    assert await ledger.reserve((p,), (False,), JOIN) == "sealed"
    assert not await sources(database)


async def test_standalone_store_and_partial_settlement_cannot_commit(database):
    db = database
    other = (*ONE[:3], 14, ONE[4])
    await db.execute(
        """INSERT INTO grant_target (guild_id, member_id, joined_at, role_id)
           VALUES ($1,$2,$3,14)""", *ONE[:3]
    )
    # This batch exercises storage independently of the single-tier intake.
    ledger = _Ledger(db)
    p = _producer(XP, 0, SYSTEM)
    q = _producer(XP, 0, SYSTEM, event=p.event, target=other)
    steps = (_wire(p, False), _wire(q, False))
    identities = (_identity(p), _identity(q))
    async with db.acquire() as conn:
        assert await store.reserve_batch(conn, p.event, steps, JOIN, decide, identities) == "blocked"
    async with db.acquire() as conn, conn.transaction():
        for invalid in (iter(steps), steps * 13, (list(steps[0]), steps[1])):
            assert await store.reserve_batch(conn, p.event, invalid, JOIN, decide, identities) == "blocked"
    assert not await db.fetchval("SELECT count(*) FROM grant_request")
    ticket = await ledger.reserve((p, q), (False, False), JOIN)
    assert ticket == Reservation((p, q), (Delta.ADD, Delta.ADD))
    async with db.acquire() as conn, conn.transaction():
        args = conn, _membership(ONE), p.event
        assert not await store.finish_batch(*args, steps[:1], identities[:1], ("add",))
        assert not await store.finish_batch(*args, steps, identities, ("add", "remove"))
        assert not await store.finish_batch(*args, steps, (identities[0], "[]"), ("add", "add"))
    assert not await sources(db)
    assert not await sources(db, other)
    assert await ledger.confirm(ticket)
    assert await sources(db) == await sources(db, other) == {("xp", "1")}


@pytest.mark.parametrize("damage", ["mode", "limit", "post", "order", "option", "deleted"])
async def test_real_menu_columns_guard_even_when_gateway_is_stale(database, damage):
    from services.role_menu_grants import submit_menu

    port = await _menu_port(database)
    read = await _menu_read(database, port, "1", 0, (), True)
    statements = {
        "mode": "UPDATE role_menus SET mode='verify' WHERE menu_id=1",
        "limit": "UPDATE role_menus SET max_roles=1 WHERE menu_id=1",
        "post": "UPDATE role_menus SET message_id=501 WHERE menu_id=1",
        "order": "UPDATE role_menu_options SET position=3 WHERE menu_id=1 AND role_id=13",
        "option": "UPDATE role_menu_options SET role_id=15 WHERE menu_id=1 AND role_id=14",
        "deleted": "UPDATE role_menus SET message_id=NULL WHERE menu_id=1",
    }
    await database.execute(statements[damage])
    assert await submit_menu(read, port) == "blocked"
    assert not port.sent and not await sources(database)


async def test_verify_mode_retains_prior_selection_and_counts_it_toward_limit(database):
    from dataclasses import replace
    from services.role_menu_grants import submit_menu

    port = await _menu_port(database)
    original = await _menu_read(database, port, "1", 0, (), True)
    assert await submit_menu(original, port) == "confirmed"
    await database.execute("UPDATE role_menus SET mode='verify',max_roles=1 WHERE menu_id=1")
    for chosen, expected in [(frozenset(), "unchanged"), (frozenset({14}), "invalid")]:
        read = await _menu_read(database, port, "1", 1, {"1"}, False)
        port.selection = replace(read.selection, verify_only=True, max_roles=1, revision=2, chosen=chosen)
        assert await submit_menu(await port.read(port.selection.event), port) == expected
    assert port.sent == [(13, Delta.ADD)]
    assert await sources(database) == {("menu", "1")}


@pytest.mark.parametrize("kind", [Kind.XP, Kind.TENURE])
async def test_earned_crossing_records_second_source_before_role_filtering(database, kind):
    from dataclasses import replace
    from services.role_earned_grants import EarnedCrossing, EarnedRead, grant_earned
    from services.role_menu_grants import submit_menu

    db = database
    port = await _menu_port(db)
    read = await _menu_read(db, port, "1", 0, (), True)
    assert await submit_menu(read, port) == "confirmed"
    remote = _Discord()
    remote.held = port.held
    crossing = EarnedCrossing(uuid4(), Target(*ONE[:4]), ONE[4], 1, kind, 2, 33, 5, 4, 5, 1, 77)

    ledger = await _earned_ledger(db, crossing)

    async def current(event):
        assert event == crossing.event
        return EarnedRead(crossing, True, True, False, False)

    assert await grant_earned(crossing, ledger, remote, read_current=current) == "confirmed"
    assert not remote.sent
    earned = Source(kind, "2:33")
    read = await _menu_read(db, port, "1", 2, {"1"}, False)
    first, second = read.selection.options
    port.selection = replace(read.selection, options=(replace(first, sources=first.sources | {earned}), second))
    assert await submit_menu(await port.read(port.selection.event), port) == "confirmed"
    assert await sources(db) == {(kind.value, "2:33")}
    assert port.sent == [(13, Delta.ADD)] and port.held == {13}


@pytest.mark.parametrize("kind", [Kind.RULE, Kind.REACTION, Kind.WELCOME, Kind.ADVENTURE])
async def test_staff_revocation_blocks_new_source_events_until_explicit_restore(database, kind):
    from dataclasses import replace
    from services.role_grant_events import EventRead, GrantEvent, submit_event

    class Port(_Discord):
        async def read(self, event):
            item = self.current
            assert event == item.event
            presence = item.action is Action.GRANT if item.kind is Kind.REACTION else None
            return EventRead(item, item.evidence().authority, True, True, 13 in self.held, presence)

    port, ledger = Port(), GrantLedgerStore(database)
    extra = {"action_id": 88} if kind is Kind.RULE else {"message_id": 334, "emoji": "custom/123"} if kind is Kind.REACTION else {}
    first = GrantEvent(uuid4(), Target(*ONE[:4]), ONE[4], 0, kind, Action.GRANT, 11, 1,
                       12 if kind is Kind.REACTION else 77, **extra)
    revoke = GrantEvent(uuid4(), Target(*ONE[:4]), ONE[4], 1, Kind.STAFF, Action.REVOKE, 99, 1, 100)
    for item, expected in (
        (first, "confirmed"), (revoke, "confirmed"),
        (replace(first, event=uuid4(), revision=2), "blocked"),
        (replace(revoke, event=uuid4(), revision=2, action=Action.RESTORE), "confirmed"),
        (first, "confirmed"),
    ):
        port.current = item
        assert await submit_event(item, ledger, port) == expected
    assert await sources(database) == {("staff", "99")}
    assert port.sent == [(13, Delta.ADD), (13, Delta.REMOVE), (13, Delta.ADD)]


async def test_verify_limit_counts_other_sources_without_adopting_them(database):
    from dataclasses import replace
    from services.role_menu_grants import submit_menu

    port = await _menu_port(database)
    remote = _Discord()
    assert await _run(database, remote, _producer(XP, 0, SYSTEM)) == "confirmed"
    port.held = remote.held
    await database.execute("UPDATE role_menus SET mode='verify',max_roles=1 WHERE menu_id=1")
    original = await _menu_read(database, port, "1", 1, (), False)
    first, second = original.selection.options
    port.selection = replace(
        original.selection, verify_only=True, max_roles=1, chosen=frozenset({14}),
        options=(replace(first, sources=frozenset({Source(Kind.XP, "1")})), second)
    )
    assert await submit_menu(await port.read(port.selection.event), port) == "invalid"
    assert not port.sent and await sources(database) == {("xp", "1")}


@pytest.mark.parametrize("damage", ["none", "expired_early", "renewal", "membership", "gone"])
async def test_timer_acknowledgement_recovery_needs_same_enrollment_and_schedule(database, damage):
    from dataclasses import replace
    from services.role_grant_recovery import DeliveryProof
    from services.role_timer_grants import TimerExpiry, expire_timer, recover_expiry

    db, ledger, remote = database, GrantLedgerStore(database), _Discord()
    p = _producer(TIMER, 0, STAFF)
    assert await coordinate_grants((p,), ledger, remote, clock=lambda: JOIN) == "confirmed"
    task = TimerExpiry(uuid4(), Target(*ONE[:4]), ONE[4], 1, Source(Kind.TIMER, "1"), DUE, 1, 77)
    current = task

    async def lookup(target, source):
        return current

    async def lose():
        return False

    remote.fault = lose
    assert await expire_timer(task, ledger, remote, read_current=lookup, clock=lambda: DUE) == "review"
    ticket = Reservation((task.evidence(),), (Delta.REMOVE,))

    async def verify():
        nonlocal current
        if damage == "membership":
            assert await _erase(db, _membership(ONE))
        if damage == "renewal":
            current = replace(task, deadline=DUE + timedelta(hours=1))
        if damage == "gone":
            current = None
        return (DeliveryProof(task.evidence(), Delta.REMOVE),)

    status = await recover_expiry(
        task, ticket, ledger, remote, verify, read_current=lookup,
        clock=lambda: JOIN if damage == "expired_early" else DUE
    )
    assert status == ("confirmed" if damage == "none" else "review")
    if damage != "membership":
        assert await sources(db) == (set() if damage == "none" else {("timer", "1")})
    assert remote.sent == [(13, Delta.ADD), (13, Delta.REMOVE)]


@pytest.mark.parametrize("damage", ["none", "lost", "reenrolled", "exempt"])
async def test_earned_gateway_uses_the_active_generation_on_both_sides_of_source_read(database, damage):
    from types import SimpleNamespace as NS
    from unittest.mock import AsyncMock
    import discord
    from services.role_earned_grants import EarnedCrossing, EarnedRead, grant_earned
    from services.role_grant_membership import ActiveMembership, MembershipGateway

    db = database
    guild = NS(id=11, unavailable=False, owner_id=99)
    member = NS(id=12, joined_at=JOIN, guild=guild, roles=[])
    guild.me = NS(id=77, guild=guild, top_role=NS(id=88, position=4, guild=guild),
                  guild_permissions=discord.Permissions(manage_roles=True))
    role = NS(id=13, guild=guild, name="Crew", position=2, managed=False, is_default=lambda: False)
    guild.get_role = lambda rid: role if rid == 13 else None
    guild.get_member = lambda uid: member if uid == 12 else None
    guild.fetch_member = AsyncMock(return_value=member)
    client = NS(get_guild=lambda gid: guild if gid == 11 else None, user=NS(id=77))
    crossing = EarnedCrossing(uuid4(), Target(*ONE[:4]), ONE[4], 0, Kind.XP, 2, 33, 5, 4, 5, 1, 77)

    async def active(gid, uid):
        from utils.db.role_grant_enrollment import read_active
        row = await read_active(db, gid, uid)
        return ActiveMembership(*row) if row else None

    class Remote(_Discord):
        async def apply(self, p, change):
            member.roles = [role]
            return await super().apply(p, change)

    remote = Remote()
    gateway = MembershipGateway(remote, client, active, clock=lambda: JOIN)
    calls = 0

    async def read(event):
        nonlocal calls
        calls += 1
        if calls == 3 and damage in ("lost", "reenrolled"):
            assert await _erase(db, _membership(ONE))
            if damage == "reenrolled":
                await db.execute("INSERT INTO grant_member VALUES ($1,$2,$3,$4)", *ONE[:3], uuid4())
        return EarnedRead(crossing, True, True, False, calls == 3 and damage == "exempt")

    ledger = await _earned_ledger(db, crossing)
    result = await grant_earned(crossing, ledger, gateway, read_current=read)
    assert result == ("confirmed" if damage == "none" else "review")
    assert remote.sent == ([(13, Delta.ADD)] if damage == "none" else [])


async def _earned_ledger(db, crossing):
    from services.role_earned_intake import capture

    async with db.acquire() as conn, conn.transaction():
        assert await capture(conn, crossing, correction=False, exempt=False)

    async def eligible(conn, item):
        assert item == crossing and conn.is_in_transaction()
        return True

    return EarnedLedger(db, crossing, eligible)


@pytest.mark.parametrize("kind", [Kind.XP, Kind.TENURE])
async def test_earned_settlement_rechecks_the_committed_witness(database, kind):
    from dataclasses import replace
    from services.role_earned_grants import EarnedCrossing
    from services.role_earned_intake import load_crossing
    from utils.db.role_grant_enrollment import erase

    db = database
    c = EarnedCrossing(uuid4(), Target(*ONE[:4]), ONE[4], 0, kind, 2, 33, 5, 4, 5, 1, 77)
    ledger = await _earned_ledger(db, c)
    ticket = await ledger.reserve((c.evidence(),), (False,), JOIN)
    assert ticket == Reservation((c.evidence(),), (Delta.ADD,))
    assert await ledger.pending(ticket)
    assert not await GrantLedgerStore(db).confirm(ticket)
    for forged in (replace(c, previous=3), replace(c, current=6)):
        other = EarnedLedger(db, forged, ledger.lock_eligibility)
        assert not await other.pending(ticket)
        assert not await other.confirm(ticket)

    async def lost_eligibility(conn, item):
        return False

    stale = EarnedLedger(db, c, lost_eligibility)
    assert not await stale.pending(ticket)
    assert not await stale.confirm(ticket)
    assert not await sources(db)
    async with db.acquire() as conn, conn.transaction():
        assert await erase(conn, _membership(ONE))
    assert await load_crossing(db, c.event) is None
    assert not await ledger.confirm(ticket)


async def test_generic_ledger_cannot_mint_an_earned_role(database):
    p = _producer(XP, 0, SYSTEM)
    ledger = GrantLedgerStore(database)
    assert await ledger.reserve((p,), (False,), JOIN) == "blocked"
    assert not await sources(database)


async def test_enrollment_matches_fresh_join_and_spends_one_approval(database):
    from utils.db.role_grant_enrollment import enroll, erase, read_active

    requested = (31, 12, JOIN)
    async with database.acquire() as conn:
        await conn.execute("CREATE TEMP TABLE join_decision (approved boolean)")
        await conn.execute("INSERT INTO join_decision VALUES (true)")

        async def consume(tx, identity):
            assert tx is conn and identity == requested
            return await tx.fetchval("DELETE FROM join_decision RETURNING approved")

        async def attempt(observed):
            return await enroll(conn, requested, observed, consume_approval=consume)

        assert await attempt(requested) is None
        async with conn.transaction():
            for wrong in (
                None, ONE[:3], (31, 13, JOIN), (31, 12, JOIN.replace(tzinfo=None)),
                (31, 12, JOIN + timedelta(microseconds=1)), (31.0, 12, JOIN),
            ):
                assert await attempt(wrong) is None
            assert await read_active(conn, 31, 12) is None
            original = await attempt(requested)
            assert original and await read_active(conn, 31, 12) == original
        assert not await erase(conn, original)
        async with conn.transaction():
            assert await erase(conn, original)
            assert await attempt(requested) is None
            assert await read_active(conn, 31, 12) is None


async def test_enrollment_never_adopts_an_existing_generation(database):
    from utils.db.role_grant_enrollment import enroll, erase, read_active

    old = _membership(ONE)
    request = uuid4()
    assert await reserve(database, ONE, request, 0, XP, held=False) == "reserved"
    assert await complete(database, request) == "confirmed"

    async def approve(tx, identity):
        return True

    async def register(join):
        async with database.acquire() as conn, conn.transaction():
            return await enroll(conn, join, join, consume_approval=approve)

    assert await register(ONE[:3]) is None
    assert await register((11, 12, JOIN + timedelta(seconds=1))) is None
    assert await sources(database)
    async with database.acquire() as conn, conn.transaction():
        assert await erase(conn, old)
    winners = await asyncio.gather(register(ONE[:3]), register(ONE[:3]))
    assert winners.count(None) == 1
    fresh = next(item for item in winners if item)
    assert fresh[:3] == old[:3] and fresh[3] != old[3]
    async with database.acquire() as conn, conn.transaction():
        assert not await erase(conn, old)
        assert not await _lock_member(conn, old)
        assert await read_active(conn, 11, 12) == fresh
        assert await read_active(conn, 21, 12) == _membership(OTHER)
        assert not await conn.fetchval("SELECT true FROM grant_target WHERE guild_id=11")
        assert not await conn.fetchval("SELECT true FROM grant_request WHERE guild_id=11")
        assert not await conn.fetchval("SELECT true FROM grant_source")



def _earned_candidate(kind=Kind.XP):
    from services.role_earned_grants import EarnedCrossing

    return EarnedCrossing(uuid4(), Target(*ONE[:4]), ONE[4], 0, kind, 3, 5, 6, 4, 7, 1, 21)


async def _commit_crossing(db, item, *, correction=False, exempt=False):
    from services.role_earned_intake import capture

    async with db.acquire() as conn, conn.transaction():
        return await capture(conn, item, correction=correction, exempt=exempt)


@pytest.mark.parametrize("kind", [Kind.XP, Kind.TENURE])
async def test_crossing_atomic_commit_and_first_tier_race(database, kind):
    from dataclasses import replace
    from services.role_earned_intake import capture, load_crossing

    db, item = database, _earned_candidate(kind)
    async with db.acquire() as conn:
        assert not await capture(conn, item, correction=False, exempt=False)
        with pytest.raises(RuntimeError, match="producer rollback"):
            async with conn.transaction():
                assert await capture(conn, item, correction=False, exempt=False)
                assert await load_crossing(conn, item.event) is None
                assert await load_crossing(db, item.event) is None
                raise RuntimeError("producer rollback")
    assert await load_crossing(db, item.event) is None
    race = (item, replace(item, event=uuid4(), current=8))
    inserted = await asyncio.gather(*(_commit_crossing(db, c) for c in race))
    assert sorted(inserted) == [False, True]
    winner = race[inserted.index(True)]
    assert await load_crossing(db, winner.event) == winner
    with pytest.raises(asyncpg.UniqueViolationError):
        await _commit_crossing(db, replace(winner, threshold_id=9))
    assert not await _commit_crossing(db, replace(winner, event=uuid4(), config_revision=2))
    assert await load_crossing(db, winner.event) == winner
    with pytest.raises(asyncpg.CheckViolationError):
        await db.execute("UPDATE grant_earned_crossing SET threshold_id=9")
    with pytest.raises(asyncpg.CheckViolationError):
        await db.execute("DELETE FROM grant_earned_crossing")
    assert await _erase(db, _membership(ONE))
    assert await load_crossing(db, winner.event) is None
    await db.execute("INSERT INTO grant_member VALUES ($1,$2,$3,$4)", *ONE[:3], uuid4())
    await db.execute(
        "INSERT INTO grant_target (guild_id,member_id,joined_at,role_id) VALUES ($1,$2,$3,$4)",
        *ONE[:4],
    )
    assert not await _commit_crossing(db, winner)


@pytest.mark.parametrize("flags", [{"correction": True}, {"exempt": True}])
async def test_crossing_denial_cannot_be_replayed_as_new_earning(database, flags):
    from dataclasses import replace
    from services.role_earned_intake import load_crossing

    item = _earned_candidate()
    assert not await _commit_crossing(database, item, **flags)
    assert not await _commit_crossing(database, item)
    assert not await _commit_crossing(database, replace(item, event=uuid4()))
    assert await load_crossing(database, item.event) is None


async def test_earned_capture_loses_authority_after_staff_intervention(database):
    from dataclasses import replace
    from services.role_earned_intake import load_crossing

    item = _earned_candidate()
    assert await _commit_crossing(database, item)
    for revision, change in enumerate((REVOKE, RESTORE)):
        event = uuid4()
        assert await reserve(database, ONE, event, revision, change, held=False) == "reserved"
        assert await complete(database, event) == "confirmed"
        assert await load_crossing(database, item.event) is None
    assert not await _commit_crossing(database, replace(item, event=uuid4(), revision=2))




async def test_earned_capture_requires_explicit_target_setup(database):
    from dataclasses import replace
    from utils.db.role_grant_enrollment import enroll

    async def approve(conn, identity):
        return True

    join = (31, 12, JOIN)
    async with database.acquire() as conn, conn.transaction():
        member = await enroll(conn, join, join, consume_approval=approve)
    item = replace(_earned_candidate(), target=Target(*join, 13), enrollment=member[3])
    with pytest.raises(RuntimeError, match="Missing authenticated"):
        await _commit_crossing(database, item)
    assert not await database.fetchval("SELECT true FROM grant_target WHERE guild_id=31")


async def test_eligibility_locks_before_member_and_rechecks_after_wait(database):
    db, item = database, _earned_candidate()
    assert await _commit_crossing(db, item)

    async def competing_change(conn, candidate):
        # A concurrent producer must still be able to lock membership while
        # settlement is waiting for its progression/configuration locks.
        async with db.acquire() as other, other.transaction():
            await other.execute("SET LOCAL lock_timeout='500ms'")
            assert await _lock_member(other, _membership(ONE))
            assert await _erase(other, _membership(ONE))
        return True

    ledger = EarnedLedger(db, item, competing_change)
    result = await ledger.reserve((item.evidence(),), (False,), JOIN)
    assert not isinstance(result, Reservation)
    assert not await db.fetchval("SELECT true FROM grant_request")


async def test_private_crossing_projection_is_scoped_and_hides_internal_keys(database):
    item = _earned_candidate()
    assert await _commit_crossing(database, item)
    async with database.acquire() as conn, conn.transaction():
        payload, _ = await _private_handoff(conn, _membership(ONE), authenticated_scope=ONE[:2])
        assert str(item.event) not in payload and str(item.enrollment) not in payload
        assert json.loads(payload)["roles"][0]["crossings"] == [
            {"kind": "xp", "threshold": 6, "before": 4, "after": 7, "eligible_at_intake": True}
        ]
        other, _ = await _private_handoff(conn, _membership(OTHER), authenticated_scope=OTHER[:2])
        assert not json.loads(other)["roles"][0]["crossings"]



async def test_committed_earnings_found_after_restart_without_replay(database):
    from dataclasses import replace
    from utils.db.role_grant_enrollment import unsubmitted_crossings

    db, item = database, _earned_candidate()
    ledger = await _earned_ledger(db, item)

    async def scan(member, after=None):
        async with db.acquire() as conn, conn.transaction():
            return await unsubmitted_crossings(conn, member, after=after)

    member = _membership(ONE)
    assert await scan(_membership(OTHER)) == ((), None)
    assert await scan((*ONE[:3], uuid4())) is None
    assert await scan(member) == (((item.event, False),), None)
    # A refused event has a durable key too. Never queue it a second time.
    assert await ledger.reserve((item.evidence(),), None, JOIN) == "blocked"
    assert await scan(member) == ((), None)
    events = set()
    for i in range(33):
        next_item = replace(item, event=uuid4(), threshold_id=100 + i)
        assert await _commit_crossing(db, next_item)
        events.add(next_item.event)
    page, cursor = await scan(member)
    assert len(page) == 32 and cursor == page[-1][0]
    tail, end = await scan(member, cursor)
    assert len(tail) == 1 and end is None
    assert {e for e, stale in page + tail if not stale} == events
    async with db.acquire() as conn, conn.transaction():
        with pytest.raises(_ExportTooLarge):
            await _private_handoff(conn, member, authenticated_scope=ONE[:2])
    event = uuid4()
    assert await reserve(db, ONE, event, 0, MENU, held=False) == "reserved"
    assert await complete(db, event) == "confirmed"
    changed, _ = await scan(member)
    assert len(changed) == 32 and all(stale for _, stale in changed)
    assert await _erase(db, member)
    assert await scan(member) is None



async def test_event_collision_aborts_the_whole_progression_transaction(database):
    from dataclasses import replace
    from services.role_earned_intake import capture

    db, item = database, _earned_candidate()
    async with db.acquire() as conn:
        with pytest.raises(asyncpg.UniqueViolationError):
            async with conn.transaction():
                assert await capture(conn, item, correction=False, exempt=False)
                other = replace(item, threshold_id=10, threshold=7)
                await capture(conn, other, correction=False, exempt=False)
        assert not await conn.fetchval("SELECT true FROM grant_earned_crossing")
        async with conn.transaction():
            assert await capture(conn, item, correction=False, exempt=False)
            assert await capture(conn, replace(other, event=uuid4()), correction=False, exempt=False)
        assert await conn.fetchval("SELECT count(*) FROM grant_earned_crossing") == 2


async def _approval_decision(conn):
    return uuid4(), await conn.fetchval("SELECT clock_timestamp()")


async def test_provision_spends_one_committed_decision_for_exact_unheld_roles(database):
    from utils.db.role_grant_enrollment import (
        cancel_approval, erase, issue_approval, provision_enrollment, read_active,
    )

    join = (31, 12, JOIN.replace(year=2020))
    roles = (13, 14)

    async def redeem(conn, token, observed=join, actor=77, ids=roles,
                     held=frozenset({17}), allowed=True):
        return await provision_enrollment(
            conn, join, observed, actor, token, authorized=allowed,
            manageable_ids=ids, held_ids=held,
        )

    async with database.acquire() as conn, conn.transaction():
        for invalid in ((), (13, 13), (31,), (True,), (14, 13), (0,), tuple(range(100, 351))):
            assert await issue_approval(conn, join, 77, invalid, decision=await _approval_decision(conn), authorized=True) is None
        assert await issue_approval(conn, join, 77, roles, decision=await _approval_decision(conn), authorized=1) is None
        ticket = await issue_approval(conn, join, 77, roles, decision=await _approval_decision(conn), authorized=True)
        assert ticket and await redeem(conn, ticket) is None
    async with database.acquire() as conn, conn.transaction():
        assert await issue_approval(conn, join, 77, roles, decision=await _approval_decision(conn), authorized=True) is None
        assert await redeem(conn, uuid4()) is None
        for changes in (
            dict(observed=ONE[:3]), dict(observed=(31, 12, DUE)),
            dict(actor=78), dict(ids=(13,)), dict(ids=(13, 15)),
            dict(held=frozenset({13})), dict(held=None), dict(allowed=1),
        ):
            assert await redeem(conn, ticket, **changes) is None
        assert await read_active(conn, 31, 12) is None
        assert not await cancel_approval(conn, ONE[:3], ticket)

    async def race():
        async with database.acquire() as conn, conn.transaction():
            return await redeem(conn, ticket)

    winners = await asyncio.gather(race(), race())
    assert winners.count(None) == 1
    original = next(row for row in winners if row)
    assert await database.fetchval(
        "SELECT array_agg(role_id ORDER BY role_id) FROM grant_target WHERE guild_id=31"
    ) == [13, 14]
    assert not await database.fetchval("SELECT true FROM grant_source")
    async with database.acquire() as conn, conn.transaction():
        assert await issue_approval(conn, join, 77, roles, decision=await _approval_decision(conn), authorized=True) is None
        assert await erase(conn, original)
        assert await redeem(conn, ticket) is None
        cancelled = await issue_approval(conn, join, 77, roles, decision=await _approval_decision(conn), authorized=True)
        assert await cancel_approval(conn, join, cancelled)
        new = await issue_approval(conn, join, 77, roles, decision=await _approval_decision(conn), authorized=True)
    async with database.acquire() as conn, conn.transaction():
        assert not await cancel_approval(conn, join, cancelled)
        assert await redeem(conn, cancelled) is None
        fresh = await redeem(conn, new)
        assert fresh and fresh[3] != original[3]
        assert not await erase(conn, original)


async def test_provision_rollback_after_second_target_fails(database):
    from utils.db.role_grant_enrollment import issue_approval, provision_enrollment

    join = (31, 12, JOIN.replace(year=2020))
    async with database.acquire() as conn, conn.transaction():
        ticket = await issue_approval(conn, join, 77, (13, 14), decision=await _approval_decision(conn), authorized=True)
    async with database.acquire() as conn, conn.transaction():
        await conn.execute("ALTER TABLE grant_target ADD CONSTRAINT injected CHECK (role_id<>14)")
        with pytest.raises(asyncpg.CheckViolationError):
            await provision_enrollment(
                conn, join, join, 77, ticket, authorized=True,
                manageable_ids=(13, 14), held_ids=frozenset(),
            )
        assert await conn.fetchval("SELECT ticket FROM grant_enrollment_approval") == ticket
        for table in ("grant_member", "grant_target"):
            assert not await conn.fetchval(f"SELECT true FROM {table} WHERE guild_id=31")


async def test_expired_decisions_are_unusable_and_swept_in_pages(database):
    from utils.db.role_grant_enrollment import provision_enrollment, purge_expired_approvals

    tickets = [uuid4() for _ in range(33)]
    await database.executemany(
        """INSERT INTO grant_enrollment_approval
               (guild_id,member_id,joined_at,actor_id,ticket,role_ids,expires_at)
           VALUES (31,$1,$2,77,$3,ARRAY[13],clock_timestamp()-interval '1 minute')""",
        [(i, JOIN, token) for i, token in enumerate(tickets, start=1)],
    )
    join = (31, 1, JOIN)
    async with database.acquire() as conn, conn.transaction():
        assert await provision_enrollment(
            conn, join, join, 77, tickets[0], authorized=True,
            manageable_ids=(13,), held_ids=frozenset(),
        ) is None
        with pytest.raises(asyncpg.CheckViolationError):
            async with conn.transaction():
                await conn.execute("UPDATE grant_enrollment_approval SET actor_id=78")
        assert await purge_expired_approvals(conn) == 32
        assert await purge_expired_approvals(conn) == 1
        assert await purge_expired_approvals(conn) == 0


async def test_provision_never_waits_with_a_stale_approval_clock(database):
    from utils.db.role_grant_enrollment import issue_approval, provision_enrollment

    join = (31, 12, JOIN.replace(year=2020))
    async with database.acquire() as conn, conn.transaction():
        ticket = await issue_approval(conn, join, 77, (13,), decision=await _approval_decision(conn), authorized=True)
    async with database.acquire() as left, left.transaction():
        assert await left.fetchval(
            "SELECT ticket FROM grant_enrollment_approval FOR UPDATE"
        ) == ticket
        async with database.acquire() as right, right.transaction():
            await right.execute("SET LOCAL lock_timeout='1s'")
            assert await provision_enrollment(
                right, join, join, 77, ticket, authorized=True,
                manageable_ids=(13,), held_ids=frozenset(),
            ) is None
        assert await left.fetchval("SELECT ticket FROM grant_enrollment_approval") == ticket


@pytest_asyncio.fixture
async def xp_intake(database, monkeypatch):
    """Use actual XP and scoreboard SQL inside the disposable ledger schema."""
    from contextlib import asynccontextmanager
    from services import xp_service as xp

    await database.execute("""
        CREATE TABLE xp (
            user_id bigint, guild_id bigint, xp bigint DEFAULT 0, level int DEFAULT 0,
            messages int DEFAULT 0, last_xp bigint DEFAULT 0, PRIMARY KEY(user_id,guild_id)
        );
        CREATE TABLE score_totals (
            guild_id bigint, stat text, detail text, user_id bigint, amount bigint,
            PRIMARY KEY(guild_id,stat,detail,user_id)
        );
        CREATE TABLE score_days (
            guild_id bigint, stat text, day date, detail text, user_id bigint, amount bigint,
            PRIMARY KEY(guild_id,stat,day,detail,user_id)
        );
        CREATE TABLE role_thresholds (
            guild_id bigint, role_id bigint, level_required int, xp_auto_assign boolean
        );
        INSERT INTO role_thresholds VALUES (11,13,1,true),(11,14,2,true),(21,15,2,true);
        CREATE TABLE spent_xp_event (event uuid PRIMARY KEY);
    """)

    @asynccontextmanager
    async def transaction():
        async with database.acquire() as conn, conn.transaction():
            yield conn

    monkeypatch.setattr(xp.db, "transaction", transaction)

    async def spend(conn, item, amount):
        assert conn.is_in_transaction() and amount > 0
        if not await conn.fetchval(
            "INSERT INTO spent_xp_event VALUES ($1) ON CONFLICT DO NOTHING RETURNING true",
            item.event,
        ):
            return None
        return xp.XpRules(9, 2, 77, False, (xp.XpTier(14, 6, 2, 0), xp.XpTier(13, 5, 1, 0)))

    from uuid import NAMESPACE_URL, uuid5
    from services import role_cutover

    event = uuid5(NAMESPACE_URL, "discord:xp:88")
    item = xp.XpIntake(event, *ONE[:3], ONE[4], "chat", spend, 255, 88)
    monkeypatch.setattr(role_cutover, "_ROUTES", {11: lambda discord_id: item})
    return item


async def test_real_xp_multilevel_rollback_restart_and_duplicate(database, xp_intake):
    from services import xp_service as xp
    from utils.db.role_grant_enrollment import unsubmitted_crossings

    db = database
    async def award():
        return await xp.award_message(
            guild_id=11, user_id=12, amount=255, source="chat", now=1000,
            cooldown=0, intake=xp_intake,
        )

    with pytest.raises(RuntimeError, match="Missing authenticated"):
        await award()
    for table in ("xp", "spent_xp_event", "grant_earned_crossing", "score_days", "score_totals"):
        assert not await db.fetchval(f"SELECT count(*) FROM {table}")
    await db.execute(
        "INSERT INTO grant_target (guild_id, member_id, joined_at, role_id) VALUES ($1,$2,$3,14)",
        *ONE[:3],
    )
    result = await award()
    assert result.coordinated and result.leveled_up and result.new_level == 2
    with pytest.raises(ValueError, match="spent"):
        await award()
    assert tuple(await db.fetchrow("SELECT xp, level, messages, last_xp FROM xp")) == (255, 2, 1, 1000)
    assert dict(await db.fetch("SELECT stat, amount FROM score_totals")) == {"xp": 255, "messages": 1}
    async with db.acquire() as conn, conn.transaction():
        rows, after = await unsubmitted_crossings(conn, _membership(ONE))
        assert after is None and len(rows) == 2
        assert len({event for event, stale in rows if not stale}) == 2
    assert [tuple(r) for r in await db.fetch(
        "SELECT threshold, previous_value, current_value FROM grant_earned_crossing ORDER BY threshold"
    )] == [(1, 0, 2), (2, 0, 2)]


@pytest.mark.parametrize("damage", ["enrollment", "config", "name", "source", "exempt", "event", "amount"])
async def test_work_intake_uses_the_caller_transaction(database, xp_intake, damage, monkeypatch):
    from dataclasses import replace
    from services import xp_service as xp

    from services import role_cutover

    item = replace(xp_intake, source="work:janitor", amount=100)
    if damage == "amount":
        item = replace(item, amount=99)
    if damage == "event":
        item = replace(item, event=uuid4())
    if damage == "enrollment":
        item = replace(item, enrollment=uuid4())
    if damage == "source":
        item = replace(item, source="chat")
    if damage == "config":
        await database.execute("UPDATE role_thresholds SET level_required=3 WHERE role_id=14")
    if damage == "name":
        await database.execute("UPDATE role_thresholds SET role_id=NULL WHERE role_id=13")
    if damage == "exempt":
        async def exempt(conn, original, amount):
            return replace(await xp_intake.authorize(conn, original, amount), exempt=True)
        item = replace(item, authorize=exempt)
    monkeypatch.setattr(role_cutover, "_ROUTES", {11: lambda discord_id: item})

    async with database.acquire() as conn, conn.transaction():
        async def gain():
            return await xp.award(11, 12, 100, source="work:janitor", conn=conn, intake=item)
        if damage != "exempt":
            with pytest.raises(ValueError):
                await gain()
            assert not await conn.fetchval("SELECT true FROM xp")
            assert not await conn.fetchval("SELECT true FROM spent_xp_event")
        else:
            assert (await gain()).coordinated
            assert await conn.fetchval("SELECT eligible FROM grant_earned_crossing") is False
            assert tuple(await conn.fetchrow("SELECT xp, messages, last_xp FROM xp")) == (100, 0, 0)


async def test_pending_privacy_cancellation_and_decision_replay(database):
    from utils.db.role_grant_enrollment import (
        issue_approval, pending_approval, provision_enrollment,
    )

    join = (31, 12, JOIN.replace(year=2020))
    async with database.acquire() as conn, conn.transaction():
        decision = await _approval_decision(conn)
        # A fresh-looking decision cannot authorize a later join.
        before_join = (31, 12, decision[1] + timedelta(microseconds=1))
        assert await issue_approval(
            conn, before_join, 77, (13,), authorized=True, decision=decision
        ) is None
        for offset in (-10, 10):
            stale = (uuid4(), decision[1] + timedelta(minutes=offset))
            assert await issue_approval(
                conn, join, 77, (13,), authorized=True, decision=stale
            ) is None
        ticket = await issue_approval(conn, join, 77, (13,), authorized=True, decision=decision)
    async with database.acquire() as conn, conn.transaction():
        assert await pending_approval(conn, ONE[:3], erase_pending=True) is None
        assert await pending_approval(conn, (31, 12, DUE), erase_pending=True) is None
        assert await pending_approval(conn, (32, 12, JOIN)) == ()
        public = await pending_approval(conn, join)
        assert public == ((13,), decision[1] + timedelta(minutes=5))
        assert await pending_approval(conn, join, erase_pending=True) == public
        assert await pending_approval(conn, join) == ()
    async with database.acquire() as conn, conn.transaction():
        assert await issue_approval(
            conn, join, 77, (13,), authorized=True, decision=decision
        ) is None
        assert await provision_enrollment(
            conn, join, join, 77, ticket, authorized=True,
            manageable_ids=(13,), held_ids=frozenset(),
        ) is None
        await conn.execute(
            """INSERT INTO grant_approval_replay VALUES
               ($1,clock_timestamp()-interval '1 minute')""", uuid4()
        )
        from utils.db.role_grant_enrollment import purge_expired_approvals
        assert await purge_expired_approvals(conn) == 1
        assert await conn.fetchval("SELECT count(*) FROM grant_approval_replay") == 1


async def _pause(conn, event, *, target=ONE, reason="staff_revoke", actor=77):
    return await store.hold_for_review(
        conn, target, event, reason=reason, actor_id=actor,
        authorized=(actor, target, event, reason),
    )


async def _staff_preview(conn, member, *, scope=(11, 42)):
    return await store.review_holds(
        conn, member, authenticated_scope=scope, authorized_subject=(42, member)
    )


@pytest.mark.parametrize("when", ["before_send", "after_send"])
async def test_staff_hold_inside_coordinator_stops_dispatch_or_ack(database, when):
    """The staff transaction is independent of the worker's member turn."""
    event = uuid4()
    member = _membership(ONE)
    item = _producer(MENU, 0, HOLDER)

    class Interrupt(_Discord):
        reads = 0

        async def observe(self, original):
            self.reads += 1
            if self.reads == 2 and when == "before_send":
                await pause()
            return await super().observe(original)

    async def pause():
        async with database.acquire() as conn, conn.transaction():
            assert await _pause(conn, event)
        return True

    remote = Interrupt()
    if when == "after_send":
        remote.fault = pause
    assert await _run(database, remote, item) == "review"
    assert await _run(database, remote, item) == "review"
    assert await _run(database, remote, _producer(RESTORE, 0, STAFF)) == "review"
    assert remote.sent == ([(13, Delta.ADD)] if when == "after_send" else [])
    assert not await sources(database)
    async with database.acquire() as conn, conn.transaction():
        assert await _pending(conn, ONE[:3])
        assert await _pause(conn, event)
        assert not await _pause(conn, event, actor=78)
        assert await conn.fetchval("SELECT count(*) FROM grant_review_hold") == 1
        assert await _staff_preview(conn, member, scope=(21, 42)) is None
        assert await _staff_preview(conn, member, scope=(11, 43)) is None
        report = " ".join(await _staff_preview(conn, member))
        assert "revocation" in report and "Do not retry" in report
        assert str(event) not in report and str(ONE[4]) not in report


async def test_external_removal_freezes_whole_member_and_preserves_history(database):
    member = _membership(ONE)
    remote = _Discord()
    assert await _run(database, remote, _producer(MENU, 0, HOLDER)) == "confirmed"
    remote.held.clear()
    async with database.acquire() as conn, conn.transaction():
        revision = await conn.fetchval("SELECT projection_revision FROM grant_member WHERE guild_id=11")
        for _ in range(9):
            assert await _pause(conn, uuid4(), reason="external_removal", actor=None)
        report = await _staff_preview(conn, member)
        assert len(report) == 10 and "Additional" in report[-1]
        assert "Removal observed" in report[1]
        assert await conn.fetchval("SELECT projection_revision FROM grant_member WHERE guild_id=11") == revision + 9
        for query in (
            "UPDATE grant_review_hold SET reason=reason",
            "DELETE FROM grant_review_hold",
        ):
            with pytest.raises(asyncpg.CheckViolationError):
                async with conn.transaction():
                    await conn.execute(query)
    assert await _run(database, remote, _producer(TIMER, 1, STAFF)) == "review"
    assert await sources(database) == {MENU[1:]}
    assert remote.sent == [(13, Delta.ADD)]
    assert await reserve(database, OTHER, uuid4(), 0, TIMER, held=False) == "reserved"
    assert await _erase(database, member)
    assert not await database.fetchval("SELECT true FROM grant_review_hold")
    fresh = (*ONE[:4], uuid4())
    await database.execute("INSERT INTO grant_member VALUES ($1,$2,$3,$4)", *_membership(fresh))
    await database.execute(
        "INSERT INTO grant_target (guild_id,member_id,joined_at,role_id) VALUES ($1,$2,$3,$4)",
        *fresh[:4],
    )
    async with database.acquire() as conn, conn.transaction():
        assert not await _pause(conn, uuid4())
        assert await _staff_preview(conn, member) is None
        assert await _staff_preview(conn, _membership(fresh)) == ()


async def test_hold_requires_exact_authority_and_rolls_back(database):
    event = uuid4()
    async with database.acquire() as conn:
        assert not await _pause(conn, event)
        async with conn.transaction():
            for auth in (
                None, True, (78, ONE, event, "staff_revoke"),
                (77, OTHER, event, "staff_revoke"), (77, ONE, uuid4(), "staff_revoke"),
                (77, ONE, event, "external_removal"),
            ):
                assert not await store.hold_for_review(
                    conn, ONE, event, reason="staff_revoke", actor_id=77, authorized=auth,
                )
            assert not await _pause(conn, event, target=(*ONE[:3], 14, ONE[4]))
            assert not await _pause(conn, event, actor=True)
            assert not await _pause(conn, event, actor=None)
            assert not await _pause(conn, event, reason="external_removal")
            assert not await _pause(conn, event, reason="restore")
            with pytest.raises(asyncpg.CheckViolationError):
                async with conn.transaction():
                    await conn.execute(
                        """INSERT INTO grant_review_hold (enrollment,target_id,event,reason)
                           SELECT $1,target_id,$2,'external_removal' FROM grant_target WHERE guild_id=21""",
                        ONE[4], event,
                    )
            with pytest.raises(RuntimeError, match="abort"):
                async with conn.transaction():
                    assert await _pause(conn, event)
                    raise RuntimeError("abort")
            assert not await _needs_review(conn, ONE[:3])
            assert await _staff_preview(conn, _membership(ONE)) == ()


async def test_staff_hold_accepts_enrollment_and_event_read_from_postgres(database):
    """The driver can return UUID subclasses after restart or handoff."""
    from utils.db.role_grant_enrollment import read_active

    async with database.acquire() as conn, conn.transaction():
        member = await read_active(conn, 11, 12)
        event = await conn.fetchval("SELECT $1::uuid", uuid4())
        target = (*member[:3], 13, member[3])
        assert member == _membership(ONE)
        assert await _pause(conn, event, target=target)
        assert await _needs_review(conn, member[:3])
        assert "revocation" in " ".join(await _staff_preview(conn, member))


@pytest.mark.parametrize("departures", [("1", "2"), ("2", "1")])
@pytest.mark.parametrize("button", [True, False])
async def test_member_entrypoint_keeps_independent_menu_sources(database, monkeypatch, departures, button):
    from types import SimpleNamespace
    from uuid import uuid5, NAMESPACE_URL
    from services import role_cutover, reaction_role_service as service

    port = await _menu_port(database)
    guild = SimpleNamespace(id=11, unavailable=False)
    member = SimpleNamespace(id=12, joined_at=JOIN, guild=guild)
    if button:
        await database.execute("UPDATE role_menus SET style='button'")
    ingress = {}
    monkeypatch.setattr(role_cutover, "_ROUTES", {11: ingress.get})
    owners = set()
    for revision, key in enumerate(("1", "2", *departures)):
        interaction = 1000 + revision
        event = uuid5(NAMESPACE_URL, f"discord:menu:{interaction}")
        choose = key not in owners
        original = await _menu_read(database, port, key, revision, owners, choose, event=event)
        if button:
            from dataclasses import replace
            port.selection = replace(original.selection, style="button")
            original = await port.read(event)
        selected = (13,) if choose and not button else ()
        ingress[interaction] = role_cutover.MenuEnvelope(
            original, port, 13 if button else None, selected
        )
        args = dict(
            menu_id=int(key), member=member, guild=guild, channel_id=301,
            message_id=400 + int(key), interaction_id=interaction,
        )
        if button:
            submit = service.toggle_role
            args["clicked_role_id"] = 13
        else:
            submit = service.apply_selection
            args["selected_ids"] = list(selected)
        for mismatch in (
            dict(interaction_id=None), dict(channel_id=300), dict(message_id=500),
            dict(menu_id=3), dict(member=SimpleNamespace(id=12, joined_at=DUE, guild=guild)),
            dict(member=SimpleNamespace(id=12, joined_at=JOIN, guild=SimpleNamespace(id=11))),
            dict(member=SimpleNamespace(id=13, joined_at=JOIN, guild=guild)),
            dict(clicked_role_id=14) if button else dict(selected_ids=[14]),
        ):
            assert (await submit(**(args | mismatch))).note
        assert await sources(database) == {("menu", k) for k in owners}
        result = await submit(**args)
        assert result.receipt and not result.note and result.refresh_ids == (13, 14)
        owners.symmetric_difference_update({key})
        assert await sources(database) == {("menu", k) for k in owners}
        assert port.held == ({13} if owners else set())
        assert (await submit(**args)).note
    assert port.sent == [(13, Delta.ADD), (13, Delta.REMOVE)]


async def test_staff_pause_during_last_menu_observation_prevents_send(database):
    from services.role_menu_grants import submit_menu

    port = await _menu_port(database)
    original = await _menu_read(database, port, "1", 0, (), True)
    read = port.read
    reads = 0

    async def interrupt(event):
        nonlocal reads
        reads += 1
        if reads == 3:
            async with database.acquire() as conn, conn.transaction():
                assert await _pause(conn, uuid4())
        return await read(event)

    port.read = interrupt
    assert await submit_menu(original, port) == "review"
    assert reads == 3
    assert not port.sent and not await sources(database)


@pytest.mark.parametrize("runtime_first", [False, True])
async def test_producer_evidence_survives_driver_change(database, runtime_first):
    """The application pool installs a JSONB codec, recovery tools may not."""
    from contextlib import asynccontextmanager
    from utils.db.codec import init_connection

    class ApplicationPool:
        @asynccontextmanager
        async def acquire(self):
            async with database.acquire() as conn:
                await init_connection(conn)
                try:
                    yield conn
                finally:
                    await conn.reset_type_codec("jsonb", schema="pg_catalog")

    first, second = GrantLedgerStore(database), GrantLedgerStore(ApplicationPool())
    if runtime_first:
        first, second = second, first
    staff = _producer(("add", "staff", "42"), 0, STAFF)
    ticket = await first.reserve((staff,), (False,), JOIN)
    assert isinstance(ticket, Reservation)
    assert await database.fetchval("SELECT jsonb_typeof(producer) FROM grant_operation") == "array"
    assert await second.pending(ticket)
    assert await second.confirm(ticket)
    assert not await first.pending(ticket)
    assert await sources(database) == {("staff", "42")}


@pytest.mark.parametrize("verify", [False, True])
async def test_existing_discord_roles_cannot_bypass_menu_cap(database, verify):
    from dataclasses import replace
    from services.role_menu_grants import submit_menu

    port = await _menu_port(database)
    grant = await _menu_read(database, port, "2", 0, (), True)
    port.selection = replace(grant.selection, chosen=frozenset({13, 14}))
    assert await submit_menu(await port.read(port.selection.event), port) == "confirmed"
    await database.execute("UPDATE role_menus SET mode=$1,max_roles=1 WHERE menu_id=1",
                           "verify" if verify else "normal")
    candidate = await _menu_read(database, port, "1", 1, ("2",), True)
    first, sibling = candidate.selection.options
    port.selection = replace(
        candidate.selection, max_roles=1, verify_only=verify, chosen=frozenset({13, 14}),
        options=(first, replace(sibling, revision=1, sources=first.sources)),
    )
    bound = await port.read(port.selection.event)
    assert await submit_menu(bound, port) == "invalid"
    assert await submit_menu(bound, port) == "sealed"
    assert await sources(database) == {("menu", "2")}
    assert await sources(database, (*ONE[:3], 14, ONE[4])) == {("menu", "2")}
    assert port.sent == [(13, Delta.ADD), (14, Delta.ADD)]


async def test_changed_control_style_invalidates_same_post(database):
    from services.role_menu_grants import submit_menu

    port = await _menu_port(database)
    original = await _menu_read(database, port, "1", 0, (), True)
    await database.execute("UPDATE role_menus SET style='button' WHERE menu_id=1")
    assert await submit_menu(original, port) == "blocked"
    assert not port.sent and not await sources(database)


async def _unresolved(db, member, after=None):
    from utils.db.role_grant_enrollment import unresolved_earnings

    async with db.acquire() as conn, conn.transaction():
        return await unresolved_earnings(conn, member, after=after)


@pytest.mark.parametrize("kind", [Kind.XP, Kind.TENURE])
@pytest.mark.parametrize("grant,departure", [
    (MENU, ("release", "menu", "1")),
    (TIMER, ("expire", "timer", "1", DUE)),
])
async def test_unrepresented_earning_survives_revision_drift_and_refusal(database, kind, grant, departure):
    from services.role_earned_intake import load_crossing

    db, item = database, _earned_candidate(kind)
    ledger = await _earned_ledger(db, item)
    event = uuid4()
    assert await reserve(db, ONE, event, 0, grant, held=False) == "reserved"
    assert await complete(db, event) == "confirmed"
    assert await load_crossing(db, item.event) is None
    assert await ledger.reserve((item.evidence(),), (True,), JOIN) == "blocked"
    assert await _seal(db, _membership(ONE)) == "sealed"
    assert await reserve(db, ONE, uuid4(), 1, departure, held=True, clock=DUE) == "review"
    assert await sources(db) == {grant[1:3]}
    assert await _unresolved(db, _membership(ONE)) == (((item.event, 13, kind.value, 6),), None)
    assert await _unresolved(db, _membership(OTHER)) == ((), None)
    assert await _unresolved(db, (*ONE[:3], uuid4())) is None

    # No member-wide pause. Another target can still be assigned and released.
    other = (*ONE[:3], 14, ONE[4])
    await db.execute(
        "INSERT INTO grant_target (guild_id,member_id,joined_at,role_id) VALUES ($1,$2,$3,$4)",
        *other[:4],
    )
    for revision, change in enumerate((grant, departure)):
        event = uuid4()
        assert await reserve(
            db, other, event, revision, change, held=bool(revision),
            clock=DUE if revision else JOIN,
        ) == "reserved"
        assert await complete(db, event, target=other) == "confirmed"

    for revision, change in enumerate((REVOKE, RESTORE), start=1):
        event = uuid4()
        assert await reserve(db, ONE, event, revision, change, held=revision == 1) == "reserved"
        assert await complete(db, event) == "confirmed"
        assert await _seal(db, _membership(ONE)) == "sealed"
        assert await _unresolved(db, _membership(ONE)) == ((), None)
        assert await load_crossing(db, item.event) is None
    assert await sources(db) == {RESTORE[1:3]}
    assert await db.fetchval("SELECT last_revoke FROM grant_target WHERE guild_id=11 AND role_id=13") == 2


async def test_crossing_after_reservation_stops_pending_remove_and_settlement(database):
    from dataclasses import replace

    db = database
    event = uuid4()
    assert await reserve(db, ONE, event, 0, TIMER, held=False) == "reserved"
    assert await complete(db, event) == "confirmed"
    ledger = GrantLedgerStore(db)
    leave = _producer(END, 1, HOLDER)
    ticket = await ledger.reserve((leave,), (True,), JOIN)
    assert isinstance(ticket, Reservation) and ticket.deltas == (Delta.REMOVE,)
    assert await ledger.pending(ticket)
    assert await _commit_crossing(db, replace(_earned_candidate(), revision=1))
    assert not await ledger.pending(ticket)
    assert not await ledger.confirm(ticket)
    assert await sources(db) == {TIMER[1:3]}
    assert await db.fetchval("SELECT count(*) FROM grant_operation WHERE status='pending'") == 1


async def test_stale_new_earning_aborts_real_xp_transaction_without_burning_tier(database, xp_intake):
    from services import xp_service as xp

    event = uuid4()
    assert await reserve(database, ONE, event, 0, MENU, held=False) == "reserved"
    assert await complete(database, event) == "confirmed"
    with pytest.raises(RuntimeError, match="Stale earned-role target"):
        await xp.award_message(
            guild_id=11, user_id=12, amount=255, source="chat", now=1000,
            cooldown=0, intake=xp_intake,
        )
    for table in ("xp", "spent_xp_event", "grant_earned_crossing", "score_days", "score_totals"):
        assert not await database.fetchval(f"SELECT count(*) FROM {table}")


async def test_review_only_crossings_are_retained_without_dispatch(database):
    from dataclasses import replace
    from services.role_earned_intake import load_crossing

    db, item = database, _earned_candidate()
    async with db.acquire() as conn, conn.transaction():
        assert await _pause(conn, uuid4())
    events = set()
    for tier in range(1, 34):
        crossing = replace(item, event=uuid4(), threshold_id=tier)
        assert not await _commit_crossing(db, crossing)
        assert await load_crossing(db, crossing.event) is None
        events.add(crossing.event)
    first, cursor = await _unresolved(db, _membership(ONE))
    assert len(first) == 32 and first[-1][0] == cursor
    last, end = await _unresolved(db, _membership(ONE), cursor)
    assert len(last) == 1 and end is None
    assert {row[0] for row in first + last} == events
    assert await _erase(db, _membership(ONE))
    assert await _unresolved(db, _membership(ONE)) is None


async def test_represented_earning_and_explicit_exemption_do_not_create_review_debt(database):
    from dataclasses import replace

    db, item = database, _earned_candidate()
    ledger = await _earned_ledger(db, item)
    ticket = await ledger.reserve((item.evidence(),), (False,), JOIN)
    assert isinstance(ticket, Reservation) and await ledger.confirm(ticket)
    assert not await _commit_crossing(db, replace(item, event=uuid4()))
    denied = replace(item, event=uuid4(), threshold_id=9, revision=1)
    assert not await _commit_crossing(db, denied, exempt=True)
    assert await _unresolved(db, _membership(ONE)) == ((), None)
    assert await sources(db) == {("xp", "3:5")}


async def test_committed_earning_prevents_last_menu_removal_after_dispatch_refusal(database):
    from services.role_menu_grants import submit_menu

    port = await _menu_port(database)
    earned = _earned_candidate()
    ledger = await _earned_ledger(database, earned)
    pick = await _menu_read(database, port, "1", 0, (), True)
    assert await submit_menu(pick, port) == "confirmed"
    assert await ledger.reserve((earned.evidence(),), (True,), JOIN) == "blocked"
    leave = await _menu_read(database, port, "1", 1, ("1",), False)
    assert await submit_menu(leave, port) == "review"
    assert port.sent == [(13, Delta.ADD)]
    assert port.held == {13}
    assert await sources(database) == {("menu", "1")}
    assert await _unresolved(database, _membership(ONE)) == (((earned.event, 13, "xp", 6),), None)


@pytest.mark.parametrize("damage", ["none", "gone", "hold", "exempt", "forged"])
async def test_restart_after_no_discord_write_needs_exact_pending_plan(database, damage):
    from dataclasses import replace
    from services.role_earned_grants import EarnedRead, recover_earned

    remote = _Discord()
    assert await _run(database, remote, _producer(MENU, 0, HOLDER)) == "confirmed"
    crossing = replace(_earned_candidate(), revision=1)
    ledger = await _earned_ledger(database, crossing)
    ticket = await ledger.reserve((crossing.evidence(),), (True,), JOIN)
    assert ticket == Reservation((crossing.evidence(),), (Delta.KEEP,))
    if damage == "hold":
        async with database.acquire() as conn, conn.transaction():
            assert await _pause(conn, uuid4())
    if damage == "gone":
        remote.held.clear()
    if damage == "forged":
        ticket = replace(ticket, deltas=(Delta.ADD,))

    async def current(event):
        assert event == crossing.event
        return EarnedRead(crossing, True, True, False, damage == "exempt")

    async def proof():
        pytest.fail("No Discord call was reserved")

    fresh = EarnedLedger(database, crossing, ledger.lock_eligibility)
    result = await recover_earned(crossing, ticket, fresh, remote, proof, read_current=current)
    assert result == ("confirmed" if damage == "none" else "review")
    assert await sources(database) == ({("menu", "1"), ("xp", "3:5")} if damage == "none" else {("menu", "1")})
    assert remote.sent == [(13, Delta.ADD)]


async def test_recalculation_cannot_silently_discard_a_committed_earning(database):
    crossing = _earned_candidate()
    ledger = await _earned_ledger(database, crossing)
    ticket = await ledger.reserve((crossing.evidence(),), (False,), JOIN)
    assert await ledger.confirm(ticket)
    menu = uuid4()
    assert await reserve(database, ONE, menu, 1, MENU, held=True) == "reserved"
    assert await complete(database, menu) == "confirmed"
    assert await reserve(
        database, ONE, uuid4(), 2, ("recalculate", "xp", "3:5"), held=True
    ) == "review"
    assert await sources(database) == {("xp", "3:5"), ("menu", "1")}


@pytest.mark.parametrize("kind", [Kind.XP, Kind.TENURE])
@pytest.mark.parametrize("change", ["none", "actor", "progress", "eligibility", "absent", "pending", "hold", "revision", "damage", "kind", "rule", "race", "lost", "sealed"])
async def test_exact_earned_replay_is_a_receipt_only(database, kind, change):
    from dataclasses import replace
    from services.role_earned_grants import EarnedRead, grant_earned
    from services.role_earned_intake import load_crossing

    db, item, remote = database, _earned_candidate(kind), _Discord()
    ledger = await _earned_ledger(db, item)

    async def read(event):
        assert event == item.event
        return EarnedRead(item, True, True, False, False)

    assert await grant_earned(item, ledger, remote, read_current=read) == "confirmed"
    assert await load_crossing(db, item.event) is None
    if change == "actor":
        item = replace(item, actor_id=22)
    if change == "progress":
        item = replace(item, current=8)
    if change == "absent":
        remote.held.clear()
    if change in ("pending", "revision"):
        other = uuid4()
        assert await reserve(db, ONE, other, 1, MENU, held=True) == "reserved"
        if change == "revision":
            assert await complete(db, other) == "confirmed"
    if change == "damage":
        await db.execute("UPDATE grant_operation SET producer='[]'::jsonb")
    if change == "kind":
        item = replace(item, kind=Kind.TENURE if kind is Kind.XP else Kind.XP)
    if change == "rule":
        item = replace(item, threshold_id=7)
    if change == "sealed":
        assert await _seal(db, _membership(ONE)) == "sealed"
    if change == "lost":
        await db.execute("UPDATE grant_member SET open_events='{}'")
    if change == "hold":
        async with db.acquire() as conn, conn.transaction():
            assert await _pause(conn, uuid4())

    async def eligible(conn, candidate):
        assert candidate == item and conn.is_in_transaction()
        if change == "race":
            async with db.acquire() as other, other.transaction():
                assert await _pause(other, uuid4())
        return change != "eligibility"

    ledger = EarnedLedger(db, item, eligible)
    before = await db.fetch("SELECT * FROM grant_request ORDER BY ordinal")
    status = await grant_earned(item, ledger, remote, read_current=read)
    assert (status == "confirmed") is (change == "none")
    assert await db.fetch("SELECT * FROM grant_request ORDER BY ordinal") == before
    assert remote.sent == [(13, Delta.ADD)]


@pytest.mark.parametrize(
    "order",
    [*permutations(("timer", "menu", "xp", "tenure")), ("timer", "menu"), ("menu", "timer")],
)
@pytest.mark.parametrize("leave_first", [True, False])
async def test_linked_menu_timer_and_earned_orderings(database, order, leave_first):
    """Use a fresh authorization per step after the previous commit, never rebase one."""
    from dataclasses import replace
    from services.role_menu_grants import submit_menu
    from services.role_earned_grants import EarnedRead, grant_earned
    from services.role_timer_grants import TimerExpiry, expire_timer

    db = database
    port = await _menu_port(db)
    remote = _Discord()
    # Share a single Discord role set and write history between the real adapters.
    remote.held = port.held
    remote.sent = port.sent
    expected = set()
    departures = ("drop", "expire") if leave_first else ("expire", "drop")
    for revision, step in enumerate((*order, *departures)):
        if step in ("menu", "drop"):
            read = await _menu_read(db, port, "1", revision, (), step == "menu")
            first, second = read.selection.options
            owners = frozenset(Source(Kind(kind), key) for kind, key in expected)
            port.selection = replace(read.selection, options=(replace(first, sources=owners), second))
            status = await submit_menu(await port.read(port.selection.event), port)
            expected.symmetric_difference_update({("menu", "1")})
        elif step in ("xp", "tenure"):
            earned = replace(_earned_candidate(Kind(step)), revision=revision)
            ledger = await _earned_ledger(db, earned)

            async def current(event, original=earned):
                assert event == original.event
                return EarnedRead(original, True, True, False, False)

            status = await grant_earned(earned, ledger, remote, read_current=current)
            expected.add((step, "3:5"))
        elif step == "timer":
            producer = _producer(TIMER, revision, STAFF)
            status = await coordinate_grants((producer,), GrantLedgerStore(db), remote, clock=lambda: JOIN)
            expected.add(("timer", "1"))
        else:
            task = TimerExpiry(
                uuid4(), Target(*ONE[:4]), ONE[4], revision, Source(Kind.TIMER, "1"), DUE, 1, 77
            )

            async def timer(target, source, original=task):
                assert (target, source) == (original.target, original.source)
                return original

            status = await expire_timer(
                task, GrantLedgerStore(db), remote, read_current=timer, clock=lambda: DUE
            )
            expected.remove(("timer", "1"))
        assert status == "confirmed", (step, revision, status)
        assert await sources(db) == expected
        assert remote.held == ({13} if expected else set())
    assert remote.sent == [(13, Delta.ADD)] + ([] if expected else [(13, Delta.REMOVE)])


@pytest.mark.parametrize("reverse", [True, False])
@pytest.mark.parametrize("first", [XP, MENU, ("add", "tenure", "2")])
@pytest.mark.parametrize("early", [True, False])
async def test_contested_timer_preserves_independent_source(database, reverse, first, early):
    """Force the second connection to wait on the first before either can finish."""
    db = database
    for revision, change in enumerate((first, TIMER)):
        event = uuid4()
        assert await reserve(db, ONE, event, revision, change, held=bool(revision)) == "reserved"
        assert await complete(db, event) == "confirmed"
    if early:
        left, right = END, ("add", "timer", "1", DUE + timedelta(days=1))
    else:
        left, right = ("expire", "timer", "1", DUE), ("add", "menu", "3")
    if reverse:
        left, right = right, left
    when = JOIN + timedelta(minutes=10) if early else DUE
    winner, loser = uuid4(), uuid4()
    async with db.acquire() as a, db.acquire() as b:

        async def competitor():
            async with b.transaction():
                return await _reserve(b, ONE, loser, 2, right, held=True, clock=when)

        async def wait_for_lock(task):
            while not await a.fetchval(
                "SELECT $1::integer=ANY(pg_blocking_pids($2::integer))",
                a.get_server_pid(),
                b.get_server_pid(),
            ):
                assert not task.done(), "second reservation bypassed the member lock"

        task = None
        try:
            async with a.transaction():
                assert await _reserve(a, ONE, winner, 2, left, held=True, clock=when) == "reserved"
                task = asyncio.create_task(competitor())
                await asyncio.wait_for(wait_for_lock(task), timeout=10)
            assert await asyncio.wait_for(task, timeout=10) == "busy"
        finally:
            if task is not None:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
    assert await complete(db, winner) == "confirmed"
    assert await reserve(db, ONE, loser, 2, right, held=True, clock=when) == "sealed"
    expected = {first[1:3]}
    if reverse:
        expected.add(("timer", "1"))
        if not early:
            expected.add(("menu", "3"))
    assert await sources(db) == expected
    deadline = await db.fetchval("SELECT expires_at FROM grant_source WHERE kind='timer'")
    assert deadline == ((DUE + timedelta(days=1) if early else DUE) if reverse else None)
    assert (
        await db.fetchval("SELECT discord_delta FROM grant_operation WHERE request_id=$1", winner) == "keep"
    )
    assert not await db.fetchval("SELECT true FROM grant_operation WHERE status='pending'")

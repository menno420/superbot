"""Disposable PostgreSQL contract, deliberately outside the startup migration chain.

The tiny writers below exercise policy under a target lock. The caller still owns
authorization, fresh Discord evidence and reconciliation before confirmation.
"""

from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime, timedelta, timezone
from itertools import islice
from pathlib import Path
from uuid import UUID, uuid4

import asyncpg
import pytest
import pytest_asyncio

from services.role_grants_service import Observation, Reservation, coordinate_grants
from services.role_grant_policy import (
    Evidence, HOLDER, STAFF, SYSTEM,
    Action,
    Delta,
    GrantRequest,
    Intent,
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


# The producer must supply a durable event UUID at first intake, scoped to
# the captured enrollment. Never mint a new UUID on retry or re-enqueue.
WINDOW = 32


async def _needs_review(conn, member):
    """Check all open events and both directions of the receipt join. No LIMIT."""
    return await conn.fetchval(
        """WITH expected AS (
               SELECT ordinal, request_id, role_ids, evidence FROM grant_request
               WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND role_ids IS NOT NULL
           ), actual AS (
               SELECT * FROM grant_evidence WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3
           )
           SELECT request_count-sealed_through > $4
               OR cardinality(open_events) <> request_count-sealed_through
               OR open_events <> ARRAY(SELECT request_id FROM expected ORDER BY ordinal)
               OR EXISTS (
                   SELECT FROM grant_target t
                   WHERE t.guild_id=$1 AND t.member_id=$2 AND t.joined_at=$3
                     AND (t.state_witness <> jsonb_build_array(t.role_id, t.revision, t.revoked, t.retired)
                          OR t.source_witness <> coalesce((SELECT s.snapshot FROM grant_live_sources s WHERE s.target_id=t.target_id),'[]'::jsonb))
               )
               OR EXISTS (
                   SELECT FROM expected FULL JOIN actual USING(request_id)
                   WHERE ordinal <= sealed_through OR ordinal > request_count
                      OR role_ids IS DISTINCT FROM recorded OR mixed OR uncertain
                      OR evidence IS DISTINCT FROM snapshot
               )
           FROM grant_member WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3""",
        *member, WINDOW
    )


async def _record_evidence(conn, member, request):
    """Bind the plan and settlement under the same member lock as the write."""
    changed = await conn.fetchval(
        """UPDATE grant_request r SET evidence=e.snapshot FROM grant_evidence e
           WHERE (r.guild_id,r.member_id,r.joined_at,r.request_id)=($1,$2,$3,$4)
             AND (r.guild_id,r.member_id,r.joined_at,r.request_id)=
                 (e.guild_id,e.member_id,e.joined_at,e.request_id)
             AND r.role_ids=e.recorded RETURNING true""",
        *member, request
    )
    if not changed:
        raise RuntimeError("Incomplete grant evidence")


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


async def _pending(conn, member):
    return await conn.fetchval(
        """SELECT true FROM grant_operation JOIN grant_target USING(target_id)
           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND status='pending'""",
        *member
    )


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
                      state_witness=jsonb_build_array(role_id, revision+1, revoked, true)
               WHERE target_id=$1""",
            row["target_id"]
        )
        await conn.execute("DELETE FROM grant_source WHERE target_id=$1", row["target_id"])
        return "retired"


class _Refused(Exception):
    """Roll back all new sub-operations together, even inside another transaction."""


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


def _intake_scope(request, steps):
    """Only a known event under exactly one enrollment may consume its key."""
    if not isinstance(request, UUID) or not request.int or not 1 <= len(steps) <= 25:
        return None
    scopes = set()
    for step in steps:
        if type(step) not in (tuple, list) or not step or type(step[0]) not in (tuple, list):
            return None
        # A broken role is a payload error, not a missing enrollment.
        # Validate Target later so correcting a role cannot revive this event.
        guild, user, joined, _, generation = step[0]
        if any(type(value) is not int or not 0 < value < 2**63 for value in (guild, user)):
            return None
        if not isinstance(joined, datetime) or joined.utcoffset() is None:
            return None
        if not isinstance(generation, UUID) or not generation.int:
            return None
        scopes.add((guild, user, joined.astimezone(timezone.utc), generation))
    return scopes.pop() if len(scopes) == 1 else None


async def _batch(conn, request, steps, *, clock=JOIN):
    """Only 'reserved' permits first dispatch. Observations are never replay keys."""
    try:
        # Keep the captured scope and payload together even for a one-shot iterator.
        steps = tuple(islice(steps, 26))
        enrollment = _intake_scope(request, steps)
    except (ValueError, TypeError, OverflowError):
        return "blocked"
    if enrollment is None:
        return "blocked"
    member = enrollment[:3]
    # Freeze all valid intent fields before the first wait. Keep invalid
    # payloads out of planning, but preserve their verified scope for refusal.
    try:
        batch = GrantRequest(request, tuple(map(_intent, steps)))
    except (ValueError, TypeError, OverflowError):
        batch = None
    observations = {step[0][3]: step[3] for step in steps} if batch else {}
    async with conn.transaction():
        if await conn.fetchval("SHOW transaction_isolation") != "read committed":
            return "blocked"
        if not await _lock_member(conn, enrollment):
            return "missing"
        event = await conn.fetchrow(
            """SELECT role_ids FROM grant_request
               WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND request_id=$4""",
            *member, request
        )
        damaged = await _needs_review(conn, member)
        if damaged and event is None:
            # Missing history is evidence to retain. Never fill a gap with
            # a new refusal if the original request is still witnessed.
            witnessed = await conn.fetchval(
                """SELECT $4 = ANY(open_events) OR EXISTS (
                       SELECT FROM grant_evidence
                       WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND request_id=$4
                   ) FROM grant_member WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3""",
                *member, request
            )
            if witnessed:
                return "review"
        try:
            async with conn.transaction():
                if damaged:
                    raise _Refused("review")
                if batch is None:
                    raise _Refused("blocked")
                roles = list(batch.role_ids)
                if event is not None:
                    if event["role_ids"] is None:
                        return "sealed"
                    if event["role_ids"] != roles:
                        return "mismatch"
                else:
                    if await _pending(conn, member):
                        raise _Refused("busy")
                    ordinal = await conn.fetchval(
                        """UPDATE grant_member SET request_count=request_count+1,
                                  open_events=array_append(open_events,$4)
                           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3
                             AND request_count-sealed_through < $5
                             AND request_count < 9223372036854775807 RETURNING request_count""",
                        *member, request, WINDOW
                    )
                    if ordinal is None:
                        raise _Refused("review")
                    await conn.execute(
                        "INSERT INTO grant_request VALUES ($1,$2,$3,$4,$5,$6)",
                        *member, request, roles, ordinal
                    )
                statuses = set()
                for intent in batch.intents:
                    result = await _step(
                        conn, batch.event_id, intent, observations[intent.target.role_id],
                        replay=event is not None, clock=clock,
                    )
                    if result == "unchanged" and len(steps) > 1:
                        raise _Refused("blocked")
                    if result not in {"reserved", "pending", "confirmed", "aborted"}:
                        raise _Refused(result)
                    statuses.add(result)
                if event is None:
                    await _record_evidence(conn, member, request)
                if "pending" in statuses:
                    return "pending"
                return statuses.pop() if len(statuses) == 1 else "review"
        except _Refused as refusal:
            # Roll back the entire plan, then burn the original event under
            # the same member lock. Never overwrite an earlier receipt.
            if event is None and refusal.args[0] in ("blocked", "unchanged", "busy", "retired", "missing", "review"):
                await conn.execute(
                    "INSERT INTO grant_request VALUES ($1,$2,$3,$4,NULL,NULL,NULL)",
                    *member, request,
                )
                await conn.execute(
                    """UPDATE grant_member SET refused_count=refused_count+1
                       WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3""", *member
                )
            return refusal.args[0]


async def _step(conn, request, intent, held, *, replay, clock=JOIN):
    identity = intent.target
    row = await _lock(conn, (identity.guild_id, identity.member_id, identity.joined_at, identity.role_id))
    if row is None:
        return "missing"
    if row["retired"]:
        return "retired"
    key = row["target_id"]
    revision, exclusive = intent.expected_revision, intent.exclusive_exit
    deadline = intent.deadline
    kind, source_key = intent.source.kind.value, intent.source.key
    action = "add" if intent.action is Action.GRANT else intent.action.value
    if intent.action is Action.RELEASE and deadline is not None:
        action = "expire"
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
    renewing = False
    if action == "expire" or deadline is not None:
        if kind != "timer" or deadline is None:
            return "blocked"
        active = await conn.fetchval(
            """SELECT expires_at FROM grant_source
               WHERE target_id=$1 AND kind='timer' AND source_key=$2""", key, source_key
        )
        # The sweep's trusted observation time is separate from the captured expiry.
        if not isinstance(clock, datetime) or clock.utcoffset() is None or clock < identity.joined_at:
            return "blocked"
        if deadline <= identity.joined_at or (action == "add" and deadline <= clock):
            return "blocked"
        if action == "expire" and (active != deadline or clock < deadline):
            return "blocked"
        if action == "add" and active is not None:
            if active > deadline:
                return "blocked"
            renewing = active < deadline
    current = await conn.fetch("SELECT kind, source_key FROM grant_source WHERE target_id=$1", key)
    before = frozenset(Source(Kind(k), v) for k, v in current)
    decision = plan(
        Snapshot(identity, row["revision"], before, row["revoked"]),
        target=identity, expected_revision=revision, held=held,
        action=intent.action, source=intent.source, exclusive_exit=exclusive,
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


async def reserve(db, target, request, revision, change, *, held, exclusive=False, clock=JOIN):
    async with db.acquire() as conn, conn.transaction():
        return await _reserve(conn, target, request, revision, change, held=held, exclusive=exclusive, clock=clock)


async def finish(conn, target, request, confirmed, *, producer=None):
    """Use the same member-before-target lock order as reservation."""
    if type(confirmed) is not bool or not conn.is_in_transaction():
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
           AND status='pending' AND producer IS NOT DISTINCT FROM $5::jsonb
           RETURNING action, kind, source_key, deadline""",
        key, request, row["revision"], status, producer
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
        """UPDATE grant_target SET revision=revision+1, revoked=$2,
               state_witness=jsonb_build_array(role_id, revision+1, $2::boolean, retired),
               source_witness=coalesce(
                   (SELECT snapshot FROM grant_live_sources WHERE target_id=$1),'[]'::jsonb
               )
           WHERE target_id=$1""", key, action == "revoke" if confirmed else row["revoked"]
    )
    await _record_evidence(conn, target[:3], request)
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
    if any(len(r["sources"]) > 32 or len(r["operations"]) > WINDOW for r in roles):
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


@pytest.mark.parametrize("change", ["erasure", "settlement", "reservation", "retirement", "none"])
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
        if await _step(conn, event, intent, None, replay=True) != "pending":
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


def _original(p):
    t = p.intent.target
    return (t.guild_id, t.member_id, t.joined_at, t.role_id, p.intent.enrollment)


def _wire(p, held):
    step = p.intent
    action = "add" if step.action is Action.GRANT else step.action.value
    if step.action is Action.RELEASE and step.deadline is not None:
        action = "expire"
    change = (action, step.source.kind.value, step.source.key)
    if step.deadline is not None:
        change += (step.deadline,)
    return (_original(p), step.expected_revision, change, held, step.exclusive_exit)


def _identity(p):
    return json.dumps([p.actor_id, p.authority.value, p.config_revision, str(p.intent.enrollment)])


class _Ledger:
    """Bridge the runtime coordinator to the isolated, real PostgreSQL transactions."""

    identity = staticmethod(_identity)

    async def guard(self, conn, producers):
        return True

    def __init__(self, db):
        self.db = db

    async def reserve(self, producers, held, now):
        event = producers[0].event
        steps = [_wire(p, None if held is None else held[i]) for i,p in enumerate(producers)]
        async with self.db.acquire() as conn, conn.transaction():
            if not await self.guard(conn, producers):
                # Seal a stale intake but never modify a prior terminal receipt.
                steps = [_wire(p, None) for p in producers]
            status = await _batch(conn, event, steps, clock=now)
            if status in {"pending", "confirmed", "aborted"}:
                for p in producers:
                    row = await _lock(conn, _original(p))
                    if not await conn.fetchval(
                        """SELECT producer=$3::jsonb FROM grant_operation
                           WHERE target_id=$1 AND request_id=$2""",
                        row["target_id"], event, self.identity(p)
                    ):
                        return "mismatch"
            if status != "reserved":
                return status
            deltas = []
            for p in producers:
                row = await _lock(conn, _original(p))
                change = await conn.fetchval(
                    """UPDATE grant_operation SET producer=$3::jsonb
                       WHERE target_id=$1 AND request_id=$2 AND status='pending'
                       RETURNING discord_delta""", row["target_id"], event, self.identity(p)
                )
                deltas.append(Delta(change))
            await _record_evidence(conn, _original(producers[0])[:3], event)
            return Reservation(producers, tuple(deltas))

    async def _check(self, conn, ticket):
        first = ticket.producers[0]
        target = _original(first)
        if not await _lock_member(conn, _membership(target)) or await _needs_review(conn, target[:3]):
            return False
        if not await self.guard(conn, ticket.producers):
            return False
        roles = await conn.fetchval(
            """SELECT role_ids FROM grant_request WHERE guild_id=$1 AND member_id=$2
               AND joined_at=$3 AND request_id=$4""", *target[:3], first.event
        )
        if roles != [p.intent.target.role_id for p in ticket.producers]:
            return False
        for p, change in zip(ticket.producers, ticket.deltas, strict=True):
            if p.event != first.event or _membership(_original(p)) != _membership(target):
                return False
            if await _step(conn, p.event, p.intent, None, replay=True) != "pending":
                return False
            row = await _lock(conn, _original(p))
            if row["revision"] != p.intent.expected_revision or not await conn.fetchval(
                """SELECT producer=$3::jsonb AND discord_delta=$4 FROM grant_operation
                   WHERE target_id=$1 AND request_id=$2""", row["target_id"], p.event,
                self.identity(p), change.value
            ):
                return False
        return True

    async def pending(self, ticket):
        async with self.db.acquire() as conn, conn.transaction():
            return await self._check(conn, ticket)

    async def confirm(self, ticket):
        async with self.db.acquire() as conn, conn.transaction():
            if not await self._check(conn, ticket):
                return False
            for p in ticket.producers:
                if await finish(conn, _original(p), p.event, True, producer=self.identity(p)) != "confirmed":
                    raise RuntimeError("Cannot settle only part of a role change")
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
    from services.role_grant_recovery import DeliveryProof, recover_grants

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
        return await recover_grants(ticket, _Ledger(db), remote, verify, clock=lambda: JOIN)

    assert await recover() == ("confirmed" if damage == "none" else "review")
    if damage == "none":
        assert await recover() == "review"
        assert await _run(db, remote, remove, add) == "confirmed"
        assert await sources(db, other) == {("menu", "1")}
        assert not await sources(db)
    elif damage != "rejoin":
        assert await sources(db) == {("menu", "1")}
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


class _MenuLedger(_Ledger):
    """Lock unchanged options too. A changed-only replay cannot substitute the post."""

    def __init__(self, db, read):
        super().__init__(db)
        self.read = read

    def identity(self, p):
        selection = self.read.selection
        options = [
            [s.target.role_id, s.revision, s.revoked,
             sorted((source.kind.value, source.key) for source in s.sources)]
            for s in selection.options
        ]
        return json.dumps([
            json.loads(_identity(p)), selection.channel_id, selection.message_id,
            selection.exclusive, options, sorted(selection.chosen), sorted(self.read.held)
        ])

    async def guard(self, conn, producers):
        from services.role_grant_policy import menu_changes
        from services.role_menu_grants import _valid

        if not _valid(self.read):
            return False
        menu = self.read.selection
        target = menu.options[0].target
        original = (target.guild_id, target.member_id, target.joined_at, target.role_id, menu.enrollment)
        if not await _lock_member(conn, _membership(original)):
            return False
        changes = menu_changes(
            menu.source, menu.options, menu.chosen, exclusive=menu.exclusive, held=self.read.held
        )
        if isinstance(changes, Refusal) or len(changes) != len(producers):
            return False
        expected = {
            s.target: (action, s.revision, menu.exclusive and action is Action.RELEASE)
            for s, action in changes
        }
        for p in producers:
            step = p.intent
            if (p.event != menu.event or step.enrollment != menu.enrollment
                or p.actor_id != menu.actor_id or p.authority is not HOLDER
                or p.config_revision != menu.revision or step.source != menu.source
                or expected.get(step.target) != (step.action, step.expected_revision, step.exclusive_exit)):
                return False
        # The receipt is authoritative on replay. A stale selection must never
        # create a fresh reservation, even when its changed subset survived.
        for option in sorted(menu.options, key=lambda s: s.target.role_id):
            row = await _lock(conn, (*original[:3], option.target.role_id))
            if (row is None or row["retired"] or row["revision"] != option.revision
                or row["revoked"] != option.revoked):
                return False
            sources_now = await conn.fetch(
                "SELECT kind, source_key FROM grant_source WHERE target_id=$1", row["target_id"]
            )
            if frozenset(Source(Kind(k), v) for k, v in sources_now) != option.sources:
                return False
        return True


class _MenuPort(_Discord):
    def __init__(self, db):
        super().__init__()
        self.db = db

    async def observe(self, original):
        # Never settle through the generic changed-role reader.
        return None

    def bind(self, original):
        return _MenuLedger(self.db, original)

    async def read(self, event):
        from services.role_menu_grants import MenuRead

        if event != self.selection.event:
            return None
        options = {s.target.role_id for s in self.selection.options}
        return MenuRead(self.selection, frozenset(self.held & options), self.authorized)

    async def close(self, original, outcome):
        # A refusal/no-op leaves only a burned event key. It cannot grant access.
        menu = original.selection
        if (type(menu.options) is not tuple or not 1 <= len(menu.options) <= 25
            or type(menu.actor_id) is not int
            or not isinstance(menu.event, UUID) or not menu.event.int
            or not isinstance(menu.enrollment, UUID) or not menu.enrollment.int
            or any(not isinstance(s, Snapshot) or not isinstance(s.target, Target)
                   or s.target.member_id != menu.actor_id for s in menu.options)
            or len({(s.target.guild_id, s.target.joined_at) for s in menu.options}) != 1):
            return "blocked"
        target = menu.options[0].target
        identity = (target.guild_id, target.member_id, target.joined_at, target.role_id, menu.enrollment)
        async with self.db.acquire() as conn, conn.transaction():
            if not await _lock_member(conn, _membership(identity)):
                return "missing"
            if await conn.fetchval(
                """SELECT true FROM grant_request WHERE guild_id=$1 AND member_id=$2
                   AND joined_at=$3 AND request_id=$4""", *identity[:3], menu.event
            ):
                return "sealed"
            if outcome == "unchanged" and (
                await _pending(conn, identity[:3])
                or not await self.bind(original).guard(conn, ())
            ):
                outcome = "review"
            result = await _batch(conn, menu.event, [(identity, 0, MENU, None, False)])
            return outcome if result == "blocked" else result


async def _menu_read(db, port, key, revision, owners, choose, *, event=None):
    from services.role_menu_grants import MenuSelection

    first = Snapshot(Target(*ONE[:4]), revision, frozenset(Source(Kind.MENU, k) for k in owners))
    sibling = Snapshot(Target(*ONE[:3], 14), 0, frozenset())
    port.selection = MenuSelection(
        event or uuid4(), ONE[4], ONE[1], Source(Kind.MENU, key), 1,
        301, 400 + int(key), False, (first, sibling), frozenset({13} if choose else ())
    )
    return await port.read(port.selection.event)


async def _menu_port(db):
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
    selection = replace(original.selection, message_id=999, chosen=frozenset({13}))
    port.selection = selection
    port.held.clear()
    changed = await port.read(selection.event)
    result = await submit_menu(changed, port)
    if stage == "lost":
        assert result == "mismatch"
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
    from services.role_grant_recovery import DeliveryProof, recover_grants
    from services.role_menu_grants import _MenuGateway, submit_menu

    port = await _menu_port(database)
    original = await _menu_read(database, port, "1", 0, (), True)
    menu = original.selection

    async def lost():
        return False

    port.fault = lost
    assert await submit_menu(original, port) == "review"
    item = _producer(MENU, 0, HOLDER, event=menu.event)
    ticket = Reservation((item,), (Delta.ADD,))
    ledger = port.bind(original)

    async def verify():
        return (DeliveryProof(item, Delta.ADD),)

    assert await recover_grants(ticket, ledger, port, verify) == "review"
    if damage == "moved":
        port.selection = replace(menu, message_id=999)
    if damage == "sibling":
        port.held.add(14)
    if damage == "authority":
        port.authorized = False
    if damage == "retired":
        async with database.acquire() as conn:
            await retire(conn, (*ONE[:3], 14, ONE[4]))
    gateway = _MenuGateway(port, menu, frozenset({13}))
    result = await recover_grants(ticket, ledger, gateway, verify)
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

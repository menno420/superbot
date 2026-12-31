"""One durable receipt per earning cooldown, even if the worker vanishes."""

import asyncio
import os
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio

from core.events import bus
from services import earning_service as earn
from services import score_service
from utils import db
from utils.db import pool

USER, GUILD = 990_629, 990_630


async def clear():
    for table in (
        "economy",
        "inventory",
        "xp",
        "score_days",
        "score_totals",
        "job_progress",
        "economy_audit_log",
    ):
        await pool.execute(
            f"DELETE FROM {table} WHERE guild_id=$1 AND user_id=$2", (GUILD, USER)
        )


@pytest_asyncio.fixture
async def wallet(monkeypatch):
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("needs test Postgres")
    await db.init()
    try:
        await clear()
        monkeypatch.setattr(earn, "_pick_daily", lambda streak: (70, "tier", "star"))
        yield
    finally:
        await clear()
        await db.close()


async def collect(kind):
    if kind == "daily":
        return await earn.claim_daily(USER, GUILD)
    return await earn.work(USER, GUILD, "janitor")


async def snapshot():
    row = await db.get_xp(USER, GUILD)
    audit = await pool.fetchall(
        "SELECT delta, actor_id FROM economy_audit_log WHERE guild_id=$1 AND user_id=$2",
        (GUILD, USER),
    )
    scores = await pool.fetchall(
        "SELECT stat, amount FROM score_totals WHERE guild_id=$1 AND user_id=$2",
        (GUILD, USER),
    )
    return (
        row["coins"],
        row["xp"],
        await db.get_job_times(USER, GUILD, "janitor"),
        [(r["delta"], r["actor_id"]) for r in audit],
        {r["stat"]: r["amount"] for r in scores},
    )


async def _message(now, cooldown=60, source="chat"):
    from services import xp_service

    return await xp_service.award_message(
        guild_id=GUILD, user_id=USER, amount=7, source=source,
        now=now, cooldown=cooldown,
    )


@pytest.mark.parametrize("existing", [False, True])
async def test_chat_cooldown_admits_one_database_worker(wallet, monkeypatch, existing):
    if existing:
        await db.add_xp(USER, GUILD, 99, 940)

    # Start on two actual server connections, bypassing process-local turns.
    transaction = db.transaction
    pids = set()
    ready = asyncio.Event()

    @asynccontextmanager
    async def paired():
        async with transaction() as conn:
            pids.add(conn.get_server_pid())
            if len(pids) == 2:
                ready.set()
            await asyncio.wait_for(ready.wait(), timeout=5)
            yield conn

    # Force both initial reads to see the missing row before either INSERT.
    # An existing row locks on read, so this second barrier is only for absence.
    read = pool.fetchone
    absent = set()
    observed = asyncio.Event()

    async def paired_read(*args, **kwargs):
        row = await read(*args, **kwargs)
        if row is None and not observed.is_set():
            absent.add(kwargs["conn"].get_server_pid())
            if len(absent) == 2:
                observed.set()
            await asyncio.wait_for(observed.wait(), timeout=5)
        return row

    emit = AsyncMock()
    monkeypatch.setattr(bus, "emit", emit)
    with monkeypatch.context() as m:
        m.setattr(db, "transaction", paired)
        if not existing:
            m.setattr(pool, "fetchone", paired_read)
        results = await asyncio.gather(_message(1000), _message(1000))
    assert len(pids) == 2
    if not existing:
        assert absent == pids
    winner, = [result for result in results if result is not None]
    assert winner.new_xp == (106 if existing else 7)
    assert winner.leveled_up is existing
    row = await db.get_xp(USER, GUILD)
    assert row["xp"] == winner.new_xp
    assert row["level"] == int(existing)
    assert row["messages"] == 1 + int(existing)
    assert row["last_xp"] == 1000
    assert (await snapshot())[-1] == {score_service.XP: 7, score_service.MESSAGES: 1}
    emit.assert_not_awaited()


async def test_message_boundary_and_command_share_cooldown(wallet):
    assert await _message(1000, source="command") is not None
    assert await _message(1059) is None
    assert await _message(1060) is not None
    assert await _message(1060, source="command") is None
    assert (await snapshot())[-1] == {score_service.XP: 14, score_service.MESSAGES: 1}
    row = await db.get_xp(USER, GUILD)
    assert (row["messages"], row["last_xp"]) == (1, 1060)


async def test_disabled_message_cooldown_preserves_both_awards(wallet):
    results = await asyncio.gather(_message(1000, 0), _message(1000, 0))
    assert sorted(result.new_xp for result in results) == [7, 14]
    assert (await snapshot())[-1] == {score_service.XP: 14, score_service.MESSAGES: 2}


@pytest.mark.parametrize("failure", [asyncio.CancelledError, ConnectionError])
async def test_message_score_failure_rolls_back_cooldown(wallet, monkeypatch, failure):
    add = score_service.add

    async def fail_after_write(guild, user, stat, *args, **kwargs):
        await add(guild, user, stat, *args, **kwargs)
        if stat == score_service.MESSAGES:
            raise failure()

    with monkeypatch.context() as m:
        m.setattr(score_service, "add", fail_after_write)
        with pytest.raises(failure):
            await _message(1000)
    for table in ("xp", "score_days", "score_totals"):
        assert not await pool.fetchone(
            f"SELECT 1 FROM {table} WHERE guild_id=$1 AND user_id=$2", (GUILD, USER)
        )
    assert (await _message(1000)).new_xp == 7
    assert (await snapshot())[-1] == {score_service.XP: 7, score_service.MESSAGES: 1}


@pytest.mark.parametrize("kind", ["daily", "work"])
@pytest.mark.parametrize("failure", [asyncio.CancelledError, ConnectionError])
async def test_failure_at_cooldown_does_not_leave_payment(
    wallet, kind, failure, monkeypatch
):
    with monkeypatch.context() as m:
        name = "set_daily_claim" if kind == "daily" else "set_last_worked"
        m.setattr(db, name, AsyncMock(side_effect=failure()))
        emit = AsyncMock()
        m.setattr(bus, "emit", emit)
        with pytest.raises(failure):
            await collect(kind)
        assert await snapshot() == (0, 0, 0, [], {})
        emit.assert_not_awaited()
    result = await collect(kind)
    assert not result.wait
    assert (await collect(kind)).wait > 0


@pytest.mark.parametrize("kind", ["daily", "work"])
async def test_lost_confirmation_keeps_cooldown_and_progress(wallet, kind, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(bus, "emit", AsyncMock(side_effect=asyncio.CancelledError()))
        with pytest.raises(asyncio.CancelledError):
            await collect(kind)
    before = await snapshot()
    assert (await collect(kind)).wait > 0
    assert await snapshot() == before
    coins, xp, jobs, audit, scores = before
    assert coins > 0 and audit == [(coins, USER)]
    assert scores[score_service.COINS] == coins
    if kind == "work":
        assert jobs == scores[score_service.JOBS] == 1
        assert xp == scores[score_service.XP] == earn.JOBS["janitor"]["xp"]
    else:
        assert coins == 70 and xp == jobs == 0
        assert (await db.ensure_and_get_economy(USER, GUILD))["daily_count"] == 1


@pytest.mark.parametrize("kind", ["daily", "work"])
async def test_two_independent_callers_share_the_database_cooldown(wallet, kind):
    # Bypass the process-local decorator to exercise the row lock itself.
    async def claim():
        if kind == "daily":
            return await earn._commit_daily.__wrapped__(USER, GUILD)
        result, _ = await earn._commit_work.__wrapped__(USER, GUILD, "janitor")
        return result

    claims = await asyncio.gather(claim(), claim())
    assert sorted(bool(c.wait) for c in claims) == [False, True]
    coins, _, _, audit, _ = await snapshot()
    assert coins > 0 and audit == [(coins, USER)]


async def test_level_crossing_and_cooldown_are_visible_before_first_event(
    wallet, monkeypatch
):
    from services import economy_service, xp_service

    await db.add_xp(USER, GUILD, 99, 1)
    events = []

    async def observe(event, **kwargs):
        # Reads on a different connection must see the entire committed turn.
        progress = await db.get_xp(USER, GUILD)
        cooldown = await db.ensure_and_get_economy(USER, GUILD)
        assert progress["level"] == 1
        assert progress["xp"] == 99 + earn.JOBS["janitor"]["xp"]
        assert progress["coins"] > 0
        assert cooldown["last_worked"] > 0
        assert (kwargs["guild_id"], kwargs["user_id"]) == (GUILD, USER)
        events.append(event)

    monkeypatch.setattr(bus, "emit", observe)
    result = await collect("work")
    assert result.leveled_up and result.level == 1
    assert result.previous_level == 0
    assert (await collect("work")).wait
    assert events == [
        economy_service.EVT_BALANCE_CHANGED,
        xp_service.EVT_XP_AWARDED,
        xp_service.EVT_LEVEL_UP,
    ]


@pytest.mark.parametrize("kind", ["daily", "work"])
async def test_commit_failure_never_announces_a_reward(kind, monkeypatch):
    """Keep the commit boundary exercised even in CI without Postgres."""
    conn = object()

    @asynccontextmanager
    async def transaction():
        yield conn
        raise ConnectionError("commit not acknowledged")

    monkeypatch.setattr(db, "transaction", transaction)
    read = AsyncMock(
        return_value=dict(last_daily=0, last_worked=0, daily_count=0, daily_streak=0)
    )
    monkeypatch.setattr(db, "ensure_and_get_economy", read)
    monkeypatch.setattr(db, "increment_job", AsyncMock(return_value=1))
    monkeypatch.setattr(db, "add_xp", AsyncMock(return_value=(110, 1, True)))
    monkeypatch.setattr(score_service, "add", AsyncMock())
    credit = AsyncMock(return_value=50)
    monkeypatch.setattr(earn.economy_service, "credit_in_txn", credit)
    stamp = AsyncMock()
    monkeypatch.setattr(
        db, "set_daily_claim" if kind == "daily" else "set_last_worked", stamp
    )
    emit = AsyncMock()
    monkeypatch.setattr(bus, "emit", emit)
    with pytest.raises(ConnectionError, match="commit not acknowledged"):
        await collect(kind)
    assert read.await_args.kwargs["conn"] is conn
    assert credit.await_args.args[0] is conn
    assert stamp.await_args.kwargs["conn"] is conn
    if kind == "work":
        assert db.add_xp.await_args.kwargs["conn"] is conn
        assert db.increment_job.await_args.kwargs["conn"] is conn
    emit.assert_not_awaited()


def test_mastery_does_not_round_a_whole_coin_down():
    assert earn._job_pay("janitor", 16) == 58
    assert earn._job_pay("janitor", 17) == 58
    assert earn._job_pay("janitor", 101) == 100


@pytest.mark.parametrize("kind", ["daily", "work"])
async def test_lock_wait_cannot_backdate_the_next_claim(wallet, kind, monkeypatch):
    from types import SimpleNamespace

    clock = SimpleNamespace(now=900_000)
    monkeypatch.setattr(earn, "time", SimpleNamespace(time=lambda: clock.now))
    read = db.ensure_and_get_economy

    async def stalled(*args, **kwargs):
        row = await read(*args, **kwargs)
        clock.now += 3
        return row

    monkeypatch.setattr(db, "ensure_and_get_economy", stalled)
    result = await collect(kind)
    assert not result.wait
    key = "last_daily" if kind == "daily" else "last_worked"
    assert (await read(USER, GUILD))[key] == clock.now
    cooldown = earn._DAILY_COOLDOWN if kind == "daily" else earn._WORK_COOLDOWN
    clock.now += cooldown - 4
    assert (await collect(kind)).wait == 1


async def test_job_requirements_checked_again_without_consuming_the_turn(wallet):
    from services.economy_helpers import _available_jobs

    job = "delivery_driver"
    await db.add_xp(USER, GUILD, 2500, 1)
    await db.add_item(USER, GUILD, "car", 0)
    assert job not in await _available_jobs(USER, GUILD)
    before = await snapshot()
    assert (await earn.work(USER, GUILD, job)).unavailable
    assert await snapshot() == before

    await db.add_item(USER, GUILD, "car")
    assert job in await _available_jobs(USER, GUILD)
    await db.clear_xp(USER, GUILD)
    before = await snapshot()
    assert (await earn.work(USER, GUILD, job)).unavailable
    assert (await earn.work(USER, GUILD, "retired_job")).unavailable
    assert await db.get_job_times(USER, GUILD, job) == 0
    assert await snapshot() == before
    assert (await db.ensure_and_get_economy(USER, GUILD))["last_worked"] == 0

    await db.add_xp(USER, GUILD, 2500, 2)
    result = await earn.work(USER, GUILD, job)
    assert result.pay == result.balance == earn.JOBS[job]["pay"]
    assert result.times == 1
    assert (await collect("work")).wait > 0


async def test_standalone_level_failure_rolls_back_xp_and_cooldown(wallet, monkeypatch):
    from services import xp_service

    await db.add_xp(USER, GUILD, 99, 1)
    before = await db.get_xp(USER, GUILD)
    emit = AsyncMock()
    monkeypatch.setattr(bus, "emit", emit)
    with monkeypatch.context() as m:
        m.setattr(pool, "execute", AsyncMock(side_effect=ConnectionError("level")))
        with pytest.raises(ConnectionError, match="level"):
            await xp_service.award(GUILD, USER, 1, source="chat", now=100)

    assert await db.get_xp(USER, GUILD) == before
    assert (await snapshot())[-1] == {}
    emit.assert_not_awaited()

    # Two independent grants, one actual crossing, no replay of the failed XP.
    awards = await asyncio.gather(
        *(xp_service.award(GUILD, USER, 1, source="chat", now=101) for _ in range(2))
    )
    assert sorted(a.new_xp for a in awards) == [100, 101]
    assert sum(a.leveled_up for a in awards) == 1
    assert (await db.get_xp(USER, GUILD))["level"] == 1
    assert (await snapshot())[-1] == {score_service.XP: 2, score_service.MESSAGES: 2}
    assert [c.args[0] for c in emit.await_args_list].count(xp_service.EVT_LEVEL_UP) == 1


@pytest.mark.parametrize("failure", [asyncio.CancelledError, ConnectionError])
@pytest.mark.parametrize("action", ["chat", "reset"])
async def test_score_failure_rolls_back_xp_and_message_days(
    wallet, monkeypatch, action, failure
):
    from services import xp_service
    from utils.db import scores

    emit = AsyncMock()
    monkeypatch.setattr(bus, "emit", emit)
    await xp_service.award(GUILD, USER, 99, source="chat", now=1)
    emit.reset_mock()
    before = await db.get_xp(USER, GUILD)

    # Break after both score writes, before any acknowledgement.
    name = "add" if action == "chat" else "delete_for_member"
    write = getattr(scores, name)

    async def interrupt(*args, **kwargs):
        await write(*args, **kwargs)
        if action == "reset" or args[2] == score_service.MESSAGES:
            raise failure()

    with monkeypatch.context() as m:
        m.setattr(scores, name, interrupt)
        with pytest.raises(failure):
            if action == "chat":
                await xp_service.award(GUILD, USER, 1, source="chat", now=2)
            else:
                await xp_service.reset(GUILD, USER, source="admin:resetxp")

    assert await db.get_xp(USER, GUILD) == before
    for period in (score_service.ALL_TIME, score_service.WEEK):
        for stat, amount in ((score_service.XP, 99), (score_service.MESSAGES, 1)):
            assert await score_service.ranking(GUILD, stat, period=period) == [
                (USER, amount)
            ]
    emit.assert_not_awaited()


async def test_first_award_cannot_overtake_a_reset(wallet, monkeypatch):
    """No row existed to lock before the reset started."""
    import asyncpg

    from services import xp_service

    clear_scores = score_service.reset_member
    monkeypatch.setattr(bus, "emit", AsyncMock())
    monkeypatch.setattr(xp_service, "emit_audit_action", AsyncMock())

    async def probe_lock(*args, **kwargs):
        # The reset cannot commit while this probe is running. A separate
        # writer must wait even if this would be the member's first award.
        with pytest.raises(asyncpg.LockNotAvailableError):
            async with db.transaction() as other:
                await other.execute("SET LOCAL lock_timeout = '100ms'")
                await xp_service.award(GUILD, USER, 1, source="chat", conn=other)
        await clear_scores(*args, **kwargs)

    monkeypatch.setattr(score_service, "reset_member", probe_lock)
    await xp_service.reset(GUILD, USER, source="admin:resetxp")
    assert await xp_service.get_user_record(GUILD, USER) is None
    await xp_service.award(GUILD, USER, 1, source="chat")
    assert (await db.get_xp(USER, GUILD))["xp"] == 1
    assert (await snapshot())[-1] == {score_service.XP: 1, score_service.MESSAGES: 1}


@pytest.mark.parametrize("kind", ["daily", "work"])
async def test_subscriber_can_await_another_task_for_the_same_member(
    wallet, kind, monkeypatch
):
    from core import events
    from services import economy_service, xp_service
    from utils.member_turns import one_at_a_time

    expected = [economy_service.EVT_BALANCE_CHANGED]
    if kind == "work":
        await db.add_xp(USER, GUILD, 99, 1)
        expected.extend([xp_service.EVT_XP_AWARDED, xp_service.EVT_LEVEL_UP])

    isolated = events.EventBus()
    monkeypatch.setattr(bus, "emit", isolated.emit)
    monkeypatch.setattr(events, "_HANDLER_TIMEOUT", 1.0)
    observed = []

    @one_at_a_time
    async def refresh(guild_id, user_id):
        observed.append((guild_id, user_id))

    async def subscriber(**payload):
        # A direct call may re-enter the turn. Child tasks cannot.
        await asyncio.gather(refresh(payload["guild_id"], payload["user_id"]))

    for event in expected:
        isolated.on(event, subscriber)

    assert not (await collect(kind)).wait
    assert (await collect(kind)).wait > 0
    assert observed == [(GUILD, USER)] * len(expected)
    assert isolated.delivery_stats() == {
        event: {"ok": 1, "error": 0, "timeout": 0} for event in expected
    }


@pytest.mark.parametrize("order", ["work_first", "chat_first", "concurrent"])
async def test_work_and_chat_keep_independent_clocks(wallet, monkeypatch, order):
    from services import xp_service

    monkeypatch.setattr(bus, "emit", AsyncMock())
    if order == "work_first":
        shift = await collect("work")
        row = await db.get_xp(USER, GUILD)
        assert (row["messages"], row["last_xp"]) == (0, 0)
        record = await xp_service.get_user_record(GUILD, USER)
        assert record.xp == shift.xp > 0 and record.messages == 0
        chat = await _message(1000)
    elif order == "chat_first":
        chat = await _message(1000)
        shift = await collect("work")
    else:
        shift, chat = await asyncio.gather(collect("work"), _message(1000))
    assert not shift.wait and chat is not None
    row = await db.get_xp(USER, GUILD)
    assert (row["xp"], row["messages"], row["last_xp"]) == (shift.xp + 7, 1, 1000)
    assert (await collect("work")).wait > 0
    assert await _message(1059, source="command") is None
    assert await _message(1060, source="command") is not None
    assert await _message(1119) is None
    row = await db.get_xp(USER, GUILD)
    assert (row["xp"], row["messages"], row["last_xp"]) == (shift.xp + 14, 1, 1060)
    scores = (await snapshot())[-1]
    assert scores[score_service.MESSAGES] == 1
    assert scores[score_service.XP] == row["xp"]


async def test_first_staff_gift_and_legacy_totals_preserve_chat_evidence(wallet, monkeypatch):
    from services import xp_service

    monkeypatch.setattr(bus, "emit", AsyncMock())
    await xp_service.award(GUILD, USER, 10, source="admin:givexp", now=999)
    row = await db.get_xp(USER, GUILD)
    assert (row["xp"], row["messages"], row["last_xp"]) == (10, 0, 0)
    # Legacy direct calls default to the old message behavior.
    await db.add_xp(USER, GUILD, 5, 1000)
    await xp_service.award(GUILD, USER, 10, source="admin:modal_grant", now=1040)
    shift = await collect("work")
    row = await db.get_xp(USER, GUILD)
    assert (row["xp"], row["messages"], row["last_xp"]) == (25 + shift.xp, 1, 1000)
    assert await _message(1060) is not None
    assert (await db.get_xp(USER, GUILD))["messages"] == 2
    assert (await snapshot())[-1][score_service.MESSAGES] == 1


@pytest_asyncio.fixture
async def routed_wallet(wallet, monkeypatch):
    """Real migrated wallet and score tables, isolated disposable grant tables."""
    from datetime import datetime, timezone
    from pathlib import Path
    from uuid import NAMESPACE_URL, uuid4, uuid5

    from services import role_cutover, xp_service
    from utils.db.role_grant_enrollment import issue_approval, provision_enrollment

    schema = "shift_grants_" + uuid4().hex
    ddl = Path(__file__).parents[1] / "db" / "fixtures" / "grant_receipts.sql"
    transaction = db.transaction
    join = (GUILD, USER, datetime(2020, 12, 31, tzinfo=timezone.utc))

    @asynccontextmanager
    async def scoped():
        async with transaction() as conn:
            await conn.execute(f'SET LOCAL search_path TO "{schema}", public')
            yield conn

    async def spend(conn, item, amount):
        if not await conn.fetchval(
            "INSERT INTO spent_shift VALUES ($1) ON CONFLICT DO NOTHING RETURNING true",
            item.event,
        ):
            return None
        return xp_service.XpRules(9, 2, 77, False, (xp_service.XpTier(13, 5, 1, 0),))

    await pool.execute(f'CREATE SCHEMA "{schema}"')
    try:
        async with scoped() as conn:
            await conn.execute(ddl.read_text(encoding="utf-8"))
            await conn.execute("""
                CREATE TABLE spent_shift (event uuid PRIMARY KEY);
                CREATE TABLE role_thresholds AS
                    SELECT guild_id, role_id, level_required, xp_auto_assign
                    FROM public.role_thresholds WITH NO DATA;
            """)
            await conn.execute("INSERT INTO role_thresholds VALUES ($1,13,1,true)", GUILD)
            decision = (uuid4(), await conn.fetchval("SELECT clock_timestamp()"))
            ticket = await issue_approval(conn, join, 77, (13,), authorized=True, decision=decision)
        async with scoped() as conn:
            member = await provision_enrollment(
                conn, join, join, 77, ticket, authorized=True,
                manageable_ids=(13,), held_ids=frozenset(),
            )
        assert member
        items = {
            key: xp_service.XpIntake(
                uuid5(NAMESPACE_URL, f"discord:xp:{key}"), *member, source, spend, amount, key
            )
            for key, source, amount in (
                (100, "work:janitor", earn.JOBS["janitor"]["xp"]),
                (101, "chat", 7),
            )
        }
        monkeypatch.setattr(role_cutover, "_ROUTES", {GUILD: items.get})
        monkeypatch.setattr(db, "transaction", scoped)
        await db.add_xp(USER, GUILD, 99, 1, count_message=False, update_cooldown=False)
        yield items
    finally:
        await pool.execute(f'DROP SCHEMA "{schema}" CASCADE')


@pytest.mark.parametrize("failure", ["after_credit", "stale_join", "after_crossing"])
async def test_routed_work_rolls_back_the_whole_shift(routed_wallet, monkeypatch, failure):
    from dataclasses import replace
    from datetime import timedelta
    from services import xp_service

    item = routed_wallet[100]
    before = await snapshot()
    emit = AsyncMock()
    monkeypatch.setattr(bus, "emit", emit)
    touched = []

    async def interrupt(conn, original, amount):
        # We got here only after the real Work credit and XP increment.
        assert await conn.fetchval(
            "SELECT coins FROM xp WHERE guild_id=$1 AND user_id=$2", GUILD, USER
        ) > 0
        touched.append("credit")
        if failure == "after_credit":
            raise ConnectionError("after credit")
        return await item.authorize(conn, original, amount)

    async def reject_cooldown(*args, conn, **kwargs):
        assert await conn.fetchval("SELECT count(*) FROM grant_earned_crossing") == 1
        touched.append("crossing")
        raise ConnectionError("after crossing")

    original = replace(item, authorize=interrupt)
    if failure == "stale_join":
        original = replace(original, joined_at=item.joined_at - timedelta(seconds=1))
    routed_wallet[100] = original
    with monkeypatch.context() as m:
        m.setattr(db, "set_last_worked", reject_cooldown)
        with pytest.raises(ValueError if failure == "stale_join" else ConnectionError):
            await earn.work(USER, GUILD, "janitor", intake=original)
    assert touched == (["credit", "crossing"] if failure == "after_crossing" else ["credit"])
    emit.assert_not_awaited()
    assert await snapshot() == before
    assert (await db.ensure_and_get_economy(USER, GUILD))["last_worked"] == 0
    async with db.transaction() as conn:
        assert not await conn.fetchval("SELECT true FROM spent_shift")
        assert not await conn.fetchval("SELECT true FROM grant_earned_crossing")
    if failure == "stale_join":
        return

    routed_wallet[100] = item
    done = await earn.work(USER, GUILD, "janitor", intake=item)
    assert done.leveled_up and done.times == 1 and done.balance == done.pay > 0
    assert (await earn.work(USER, GUILD, "janitor", intake=item)).wait > 0
    assert [c.args[0] for c in emit.await_args_list].count(xp_service.EVT_LEVEL_UP) == 1
    async with db.transaction() as conn:
        assert await conn.fetchval("SELECT count(*) FROM spent_shift") == 1
        assert await conn.fetchval("SELECT count(*) FROM grant_earned_crossing") == 1


async def test_routed_chat_then_work_uses_one_real_crossing(routed_wallet, monkeypatch):
    from types import SimpleNamespace
    from cogs.xp import listener
    from services import xp_service
    from utils.guild_config_accessors import XpConfig

    item = routed_wallet[101]
    cfg = XpConfig(xp_min=1, xp_max=8, cooldown=60, announce_channel="")
    monkeypatch.setattr(listener, "get_xp_config", AsyncMock(return_value=cfg))
    monkeypatch.setattr(listener, "_xp_participation_allowed", AsyncMock(return_value=True))
    monkeypatch.setattr(listener, "time", SimpleNamespace(time=lambda: 500))
    monkeypatch.setattr(score_service, "hidden_members", AsyncMock(return_value={USER}))
    legacy = AsyncMock()
    monkeypatch.setattr(listener, "_apply_xp_threshold_roles", legacy)
    emit = AsyncMock()
    monkeypatch.setattr(bus, "emit", emit)
    message = SimpleNamespace(
        id=101, author=SimpleNamespace(id=USER, bot=False, joined_at=item.joined_at),
        guild=SimpleNamespace(id=GUILD), content="hello",
    )
    await listener.handle_message(object(), message)
    await listener.handle_message(object(), message)
    legacy.assert_not_awaited()
    done = await earn.work(USER, GUILD, "janitor", intake=routed_wallet[100])
    row = await db.get_xp(USER, GUILD)
    assert (row["xp"], row["messages"], row["last_xp"]) == (106 + done.xp, 1, 500)
    assert [c.args[0] for c in emit.await_args_list].count(xp_service.EVT_LEVEL_UP) == 1
    async with db.transaction() as conn:
        assert await conn.fetchval("SELECT count(*) FROM spent_shift") == 2
        assert tuple(await conn.fetchrow(
            "SELECT threshold, previous_value, current_value FROM grant_earned_crossing"
        )) == (1, 0, 1)
        assert await conn.fetchval("SELECT count(*) FROM grant_earned_crossing") == 1

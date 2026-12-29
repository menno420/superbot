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
            return await earn.claim_daily.__wrapped__(USER, GUILD)
        return await earn.work.__wrapped__(USER, GUILD, "janitor")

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

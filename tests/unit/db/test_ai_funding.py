"""Only the existing isolated CI Postgres job runs the transaction tests."""

import asyncio
import os
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio

from utils import db as database

from core.runtime.ai.pricing import VERSION, Units, quote
from utils.db import ai_funding as ledger
from utils.db import pool


def test_reserve_and_prices():
    assert ledger.available(100, 90, 5, 3 + 4) == 58
    assert ledger.available(101, 101, 0, 0) == 80
    assert ledger.available(100, 20, 0, 0) == 0
    assert ledger.available(100, 101, 0, 0) == 0
    assert quote("openai", "unknown", Units(1,0,0,0)) is None
    assert quote("anthropic", "claude-haiku-5-5", Units(100001,0,0,0)) is None
    assert quote("openai", "gpt-6-luna", Units(1,0,0,0)) == 1
    assert quote("openai", "gpt-6-luna", Units(0,0,0,2,2), fees_nano=(1001,)) == 3


@pytest_asyncio.fixture
async def postgres():
    await database.init()
    try:
        yield pool.get()
    finally:
        await database.close()
        await pool.close()


@pytest.mark.skipif(not os.getenv("REQUIRE_POSTGRES"), reason="isolated CI only")
async def test_last_slot_and_reconciliation(postgres):
    db = postgres
    migration = Path(__file__).resolve().parents[3] / "disbot/migrations/138_ai_funding.sql"
    await db.execute(migration.read_text(encoding="utf-8"))
    await db.execute(migration.read_text(encoding="utf-8"))
    period = uuid4()
    await db.execute("""
        INSERT INTO ai_funding
        (period_id,scope_id,source,starts,expires,observed,fresh_until,amount,remaining,external_hold)
        VALUES ($1,$2,'openai_promo',now()-interval '1 day',now()+interval '27 days',
                now(),now()+interval '1 hour',100,90,5)
    """,period,uuid4())
    first = ledger.Attempt(period, uuid4(), uuid4(), VERSION, 65)
    second = replace(first, key=uuid4())
    winners = await asyncio.gather(ledger.reserve(first),ledger.reserve(second))
    assert sum(winners) == 1
    winner = first if winners[0] else second
    assert not await ledger.reserve(winner)
    assert not await ledger.transition(winner, "settled", 1)
    assert await ledger.transition(winner, "submitted")
    assert not await ledger.transition(winner, "submitted")
    assert await ledger.transition(winner, "uncertain")
    assert not await ledger.transition(winner, "released")
    tiny = replace(first, key=uuid4(), bound=1)
    assert not await ledger.reserve(tiny)
    assert await ledger.transition(winner, "settled", 3)
    assert not await ledger.transition(winner, "settled", 2)
    now = await db.fetchval("SELECT clock_timestamp()")
    until = now + timedelta(hours=1)
    assert not await ledger.reconcile(period,now,until,89,5,(winner.key,))
    assert await ledger.reconcile(period,now,until,87,5,(winner.key,))
    assert not await ledger.reconcile(period,now,until,87,5,())
    assert await ledger.reserve(replace(tiny, bound=62))
    assert not await ledger.reserve(replace(tiny, key=uuid4()))
    assert await ledger.transition(replace(tiny, bound=62), "submitted")
    assert await ledger.transition(replace(tiny, bound=62), "settled", 63)
    assert await db.fetchval("SELECT paused FROM ai_funding WHERE period_id=$1",period)


@pytest.mark.skipif(not os.getenv("REQUIRE_POSTGRES"), reason="isolated CI only")
async def test_stale_expired_and_overlapping_grants(postgres):
    period, scope = uuid4(), uuid4()
    req = ledger.Attempt(period, uuid4(), uuid4(), VERSION, 1)
    assert not await ledger.reserve(req)
    insert = """
        INSERT INTO ai_funding
        (period_id,scope_id,source,starts,expires,observed,fresh_until,amount,remaining,external_hold)
        VALUES ($1,$2,'openai_promo',now()-interval '1 day',now()+interval '30 days',
                now()-interval '1 hour',now()-interval '1 minute',100,90,5)
    """
    await postgres.execute(insert, period, scope)
    assert not await ledger.reserve(req)
    now = await postgres.fetchval("SELECT clock_timestamp()")
    assert await ledger.reconcile(period,now,now+timedelta(minutes=1),90,5,())
    assert await ledger.reserve(req)
    await postgres.execute(insert,uuid4(),scope)
    assert not await ledger.transition(req,"submitted")
    assert await ledger.transition(req,"released")
    assert not await ledger.transition(req,"submitted")
    assert not await ledger.reserve(replace(req,key=uuid4()))


@pytest.mark.skipif(not os.getenv("REQUIRE_POSTGRES"), reason="isolated CI only")
async def test_provider_binding_floor_and_uncertainty(postgres):
    period = uuid4()
    await postgres.execute("""
        INSERT INTO ai_funding
        (period_id,scope_id,source,starts,expires,observed,fresh_until,amount,remaining,external_hold)
        VALUES ($1,$2,'anthropic',now()-interval '1 day',now()+interval '27 days',
                now(),now()+interval '1 hour',34000000,15000100,10)
    """,period,uuid4())
    attempt = ledger.Attempt(period, uuid4(), uuid4(), VERSION, 89, "anthropic")
    assert not await ledger.reserve(replace(attempt, source="openai_promo"))
    assert not await ledger.reserve(replace(attempt, bound=91))
    assert await ledger.reserve(attempt)
    assert await ledger.transition(attempt, "submitted")
    assert await ledger.transition(attempt, "uncertain")
    last = replace(attempt, key=uuid4(), bound=1)
    assert not await ledger.reserve(last)
    assert await ledger.transition(attempt, "settled", 89)
    assert await ledger.reserve(last)

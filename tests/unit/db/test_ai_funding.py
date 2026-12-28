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
from utils.db import migrations, pool


def test_reserve_and_prices():
    assert ledger.available(100, 90, 5, 3 + 4) == 58
    assert ledger.available(101, 101, 0, 0) == 80
    assert ledger.available(100, 20, 0, 0) == 0
    assert ledger.available(100, 101, 0, 0) == 0
    assert quote("openai", "unknown", Units(1, 0, 0, 0)) is None
    assert quote("anthropic", "claude-haiku-5-5", Units(1_000_001, 0, 0, 0)) is None
    assert quote("openai", "gpt-6-luna", Units(1, 0, 0, 0)) == 1
    assert quote("openai", "gpt-6-luna", Units(0, 0, 0, 2, 2), fees_nano=(1001,)) == 3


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
    # Verify the real loader before manually replaying the idempotent SQL.
    assert {141, 142} <= await migrations.applied_migration_versions()
    for table in ("word_lists", "ai_funding", "ai_attempts"):
        assert await db.fetchval("SELECT to_regclass($1)::text IS NOT NULL", table)
    migration = (
        Path(__file__).resolve().parents[3] / "disbot/migrations/142_ai_funding.sql"
    )
    await db.execute(migration.read_text(encoding="utf-8"))
    await db.execute(migration.read_text(encoding="utf-8"))
    period = uuid4()
    await db.execute(
        """
        INSERT INTO ai_funding
        (period_id,scope_id,source,starts,expires,observed,fresh_until,amount,remaining,external_hold,price_version,request_cap,actor_cap,guild_cap)
        VALUES ($1,$2,'openai_promo',now()-interval '1 day',now()+interval '27 days',
                now(),now()+interval '1 hour',100,90,5,$3,100,100,100)
    """,
        period,
        uuid4(),
        VERSION,
    )
    first = ledger.Attempt(
        period, uuid4(), uuid4(), VERSION, 65, "openai_promo", uuid4(), uuid4()
    )
    second = replace(first, key=uuid4())
    winners = await asyncio.gather(ledger.reserve(first), ledger.reserve(second))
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
    assert not await ledger.reconcile(period, now, until, 89, 5, (winner.key,))
    assert await ledger.reconcile(period, now, until, 87, 5, (winner.key,))
    assert not await ledger.reconcile(period, now, until, 87, 5, ())
    assert await ledger.reserve(replace(tiny, bound=62))
    assert not await ledger.reserve(replace(tiny, key=uuid4()))
    assert await ledger.transition(replace(tiny, bound=62), "submitted")
    assert await ledger.transition(replace(tiny, bound=62), "settled", 63)
    assert await db.fetchval("SELECT paused FROM ai_funding WHERE period_id=$1", period)


@pytest.mark.skipif(not os.getenv("REQUIRE_POSTGRES"), reason="isolated CI only")
async def test_stale_expired_and_overlapping_grants(postgres):
    period, scope = uuid4(), uuid4()
    req = ledger.Attempt(
        period, uuid4(), uuid4(), VERSION, 1, "openai_promo", uuid4(), uuid4()
    )
    assert not await ledger.reserve(req)
    insert = """
        INSERT INTO ai_funding
        (period_id,scope_id,source,starts,expires,observed,fresh_until,amount,remaining,external_hold,price_version,request_cap,actor_cap,guild_cap)
        VALUES ($1,$2,'openai_promo',now()-interval '1 day',now()+interval '30 days',
                now()-interval '1 hour',now()-interval '1 minute',100,90,5,$3,100,100,100)
    """
    await postgres.execute(insert, period, scope, VERSION)
    assert not await ledger.reserve(req)
    now = await postgres.fetchval("SELECT clock_timestamp()")
    assert await ledger.reconcile(period, now, now + timedelta(minutes=1), 90, 5, ())
    assert await ledger.reserve(req)
    await postgres.execute(insert, uuid4(), scope, VERSION)
    assert not await ledger.transition(req, "submitted")
    assert await ledger.transition(req, "released")
    assert not await ledger.transition(req, "submitted")
    assert not await ledger.reserve(replace(req, key=uuid4()))


@pytest.mark.skipif(not os.getenv("REQUIRE_POSTGRES"), reason="isolated CI only")
async def test_provider_binding_floor_and_uncertainty(postgres):
    period = uuid4()
    await postgres.execute(
        """
        INSERT INTO ai_funding
        (period_id,scope_id,source,starts,expires,observed,fresh_until,amount,remaining,external_hold,price_version,request_cap,actor_cap,guild_cap)
        VALUES ($1,$2,'anthropic',now()-interval '1 day',now()+interval '27 days',
                now(),now()+interval '1 hour',34000000,15000100,10,$3,100,100,100)
    """,
        period,
        uuid4(),
        VERSION,
    )
    attempt = ledger.Attempt(
        period, uuid4(), uuid4(), VERSION, 89, "anthropic", uuid4(), uuid4()
    )
    assert not await ledger.reserve(replace(attempt, source="openai_promo"))
    assert not await ledger.reserve(replace(attempt, bound=91))
    assert await ledger.reserve(attempt)
    assert await ledger.transition(attempt, "submitted")
    assert await ledger.transition(attempt, "uncertain")
    last = replace(attempt, key=uuid4(), bound=1)
    assert not await ledger.reserve(last)
    assert await ledger.transition(attempt, "settled", 89)
    assert await ledger.reserve(last)


async def _grant(db, period, scope):
    await db.execute(
        """
        INSERT INTO ai_funding
        (period_id,scope_id,source,starts,expires,observed,fresh_until,amount,
         remaining,external_hold,price_version,request_cap,actor_cap,guild_cap)
        VALUES ($1,$2,'openai_promo',now()-interval '1 day',now()+interval '27 days',
                now(),now()+interval '1 hour',100,100,0,$3,10,15,20)
    """,
        period,
        scope,
        VERSION,
    )
    return ledger.Attempt(
        period, uuid4(), uuid4(), VERSION, 8, "openai_promo", uuid4(), uuid4()
    )


@pytest.mark.skipif(not os.getenv("REQUIRE_POSTGRES"), reason="isolated CI only")
async def test_subcaps_include_reflected_cost_and_parallel_reservations(postgres):
    a = await _grant(postgres, uuid4(), uuid4())
    assert not await ledger.reserve(replace(a, version="unapproved"))
    assert await ledger.reserve(a)
    assert not await ledger.transition(replace(a, actor_key=uuid4()), "submitted")
    assert await ledger.transition(a, "submitted")
    assert await ledger.transition(a, "settled", 8)
    now = await postgres.fetchval("SELECT clock_timestamp()")
    assert await ledger.reconcile(
        a.period, now, now + timedelta(minutes=1), 92, 0, (a.key,)
    )
    # Reflected charges still consume the request cap. Only one more hop fits.
    b = replace(a, key=uuid4(), bound=2)
    c = replace(b, key=uuid4())
    assert sum(await asyncio.gather(ledger.reserve(b), ledger.reserve(c))) == 1
    # Actor cap spans distinct requests and guilds within this provider period.
    d = replace(a, key=uuid4(), task=uuid4(), guild_key=uuid4(), bound=6)
    assert not await ledger.reserve(d)
    assert await ledger.reserve(replace(d, bound=5))
    # Guild cap covers all actors, with no pending holds lost to a race.
    e = replace(a, key=uuid4(), task=uuid4(), actor_key=uuid4(), bound=10)
    assert await ledger.reserve(e)
    assert not await ledger.reserve(
        replace(e, key=uuid4(), task=uuid4(), actor_key=uuid4(), bound=1)
    )


@pytest.mark.skipif(not os.getenv("REQUIRE_POSTGRES"), reason="isolated CI only")
async def test_submit_rechecks_after_watermark_or_price_change(postgres):
    a = await _grant(postgres, uuid4(), uuid4())
    assert await ledger.reserve(a)
    await postgres.execute(
        "UPDATE ai_funding SET price_version='stale' WHERE period_id=$1", a.period
    )
    assert not await ledger.transition(a, "submitted")
    await postgres.execute(
        "UPDATE ai_funding SET price_version=$2 WHERE period_id=$1", a.period, VERSION
    )
    now = await postgres.fetchval("SELECT clock_timestamp()")
    assert await ledger.reconcile(a.period, now, now + timedelta(minutes=1), 27, 0, ())
    assert not await ledger.transition(a, "submitted")
    assert await ledger.transition(a, "released")
    assert await ledger.reserve(replace(a, key=uuid4(), bound=7))


@pytest.mark.skipif(not os.getenv("REQUIRE_POSTGRES"), reason="isolated CI only")
async def test_rollover_waits_for_interrupted_submission_and_late_receipt(postgres):
    scope = uuid4()
    previous = await _grant(postgres, uuid4(), scope)
    assert await ledger.reserve(previous)
    assert await ledger.transition(previous, "submitted")
    # Advance to the next period without sleeping or expiring a liability.
    await postgres.execute(
        """
        UPDATE ai_funding SET starts=now()-interval '3 days',observed=now()-interval '2 days',
            fresh_until=now()-interval '40 hours',expires=now()-interval '36 hours'
        WHERE period_id=$1
    """,
        previous.period,
    )
    current = await _grant(postgres, uuid4(), scope)
    assert not await ledger.reserve(current)
    assert await ledger.transition(previous, "uncertain")
    assert not await ledger.reserve(current)
    assert await ledger.transition(previous, "settled", 5)
    assert not await ledger.reserve(current)
    # Even advancing the watermark without explicit coverage cannot release
    # a late debit. Another provider account may not absorb it either.
    foreign = await _grant(postgres, uuid4(), uuid4())
    now = await postgres.fetchval("SELECT clock_timestamp()")
    until = now + timedelta(minutes=1)
    assert not await ledger.reconcile(
        foreign.period, now, until, 95, 0, (previous.key,)
    )
    assert not await ledger.reconcile(
        current.period, now, until, 96, 0, (previous.key,)
    )
    assert await ledger.reconcile(current.period, now, until, 100, 0, ())
    assert not await ledger.reserve(current)
    later = await postgres.fetchval("SELECT clock_timestamp()")
    assert await ledger.reconcile(current.period, later, until, 95, 0, (previous.key,))
    assert await ledger.reserve(current)
    assert not await ledger.reserve(replace(previous, key=uuid4(), bound=1))


@pytest.mark.skipif(not os.getenv("REQUIRE_POSTGRES"), reason="isolated CI only")
@pytest.mark.parametrize("pinned_luna", [False, True])
async def test_member_event_crosses_real_gateway_and_ledger_once(
    postgres, monkeypatch, pinned_luna
):
    """Two deliveries race the same event. Only one can reach the fake SDK."""
    from types import SimpleNamespace as Obj
    from unittest.mock import AsyncMock, MagicMock

    from core.runtime.ai import gateway
    from core.runtime.ai.contracts import (
        AIRequest,
        AIRequestContext,
        AIResponseMode,
        AIScope,
        AITask,
    )
    from core.runtime.ai.providers import OpenAIProvider
    from core.runtime.ai.providers.anthropic_provider import AnthropicProvider
    from services import ai_intelligence

    period = uuid4()
    await _grant(postgres, period, uuid4())
    # Leave room above the $15 Anthropic floor for one full-window hold.
    await postgres.execute(
        """UPDATE ai_funding SET amount=20000000, remaining=20000000,
           source=$2, request_cap=800000, actor_cap=1000000, guild_cap=2000000 WHERE period_id=$1""",
        period,
        "openai_promo" if pinned_luna else "anthropic",
    )
    for name, value in {
        "AI_ENABLED": "true",
        "AI_DEFAULT_PROVIDER": "anthropic",
        "AI_INTELLIGENCE_ACTIVE_GUILDS": "42",
        "AI_INTELLIGENCE_CROSS_PROVIDER_GUILDS": "42",
        (
            "AI_OPENAI_FUNDING_PERIOD" if pinned_luna else "AI_ANTHROPIC_FUNDING_PERIOD"
        ): str(period),
        "AI_FALLBACK_PROVIDER": "anthropic",
    }.items():
        monkeypatch.setenv(name, value)
    if pinned_luna:
        monkeypatch.setenv("AI_ROUTING_GENERAL_NL_ANSWER", "openai:gpt-6-luna")
    else:
        monkeypatch.delenv("AI_ROUTING_GENERAL_NL_ANSWER", raising=False)
    monkeypatch.setattr(
        gateway.ai_db, "get_guild_policy", AsyncMock(return_value={"enabled": True})
    )
    monkeypatch.setattr(
        ai_intelligence,
        "resolve_mode",
        AsyncMock(return_value=ai_intelligence.Mode("auto", "high")),
    )
    sdk = MagicMock()
    sdk.with_options.return_value = sdk
    create = sdk.chat.completions.create = AsyncMock(
        return_value=Obj(
            model="gpt-6-luna",
            usage=Obj(
                prompt_tokens=10,
                completion_tokens=2,
                model_dump=lambda: {
                    "prompt_tokens": 10,
                    "prompt_tokens_details": {
                        "cache_write_tokens": 0,
                        "cached_tokens": 0,
                    },
                    "completion_tokens": 2,
                },
            ),
            choices=[
                Obj(message=Obj(content="ok", tool_calls=[]), finish_reason="stop")
            ],
        )
    )
    if pinned_luna:
        other = Obj(name="anthropic", execute=AsyncMock())
        bot = gateway.AIGateway(
            providers={"anthropic": other, "openai": OpenAIProvider(client=sdk)}
        )
    else:
        other = Obj(name="openai", execute=AsyncMock())
        units = dict(
            input_tokens=10,
            output_tokens=2,
            cache_creation_input_tokens=0,
            cache_read_input_tokens=0,
        )
        create = sdk.messages.create = AsyncMock(
            return_value=Obj(
                model="claude-haiku-5-5",
                stop_reason="end_turn",
                content=[Obj(type="text", text="ok")],
                usage=Obj(**units, model_dump=lambda: units),
            )
        )
        bot = gateway.AIGateway(
            providers={"anthropic": AnthropicProvider(client=sdk), "openai": other}
        )
    event = AIRequest(
        AIRequestContext(
            AITask.GENERAL_NL_ANSWER, AIScope.USER, 42, 7, correlation_id=uuid4().hex
        ),
        "fixture",
        {"text": "What is a knot?"},
        mode=AIResponseMode.TEXT,
        workload="fact",
    )
    answers = await asyncio.gather(bot.execute(event), bot.execute(event))
    assert sum(a.text == "ok" for a in answers) == 1
    assert sum(a.fallback_reason == "funding_unavailable" for a in answers) == 1
    create.assert_awaited_once()
    other.execute.assert_not_awaited()
    assert create.await_args.kwargs["service_tier"] == (
        "default" if pinned_luna else "standard_only"
    )
    if not pinned_luna:
        assert create.await_args.kwargs["thinking"] == {"type": "disabled"}
    rows = await postgres.fetch(
        "SELECT state,actual FROM ai_attempts WHERE period_id=$1", period
    )
    assert [tuple(r) for r in rows] == [("settled", 2)]

"""Exercise terminal hooks, real adapter loops, failure isolation and queue limits."""

import asyncio
from dataclasses import astuple
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import discord
import pytest
from discord.ext import commands

from cogs.bootstrap_access_cog import BootstrapAccessCog
from core.runtime import interaction_router, usage, usage_commands
from core.runtime.ai.contracts import (
    AIRequest,
    AIRequestContext,
    AIScope,
    AITask,
    AIToolSpec,
)
from core.runtime.ai.providers.anthropic_provider import AnthropicProvider
from core.runtime.ai.providers.openai_provider import OpenAIProvider
from core.runtime.ai.providers.openai_moderation import OpenAIModerationProvider
from services import usage_service, usage_writer, youtube_diagnostics


@pytest.fixture
def events(monkeypatch):
    collected = []
    monkeypatch.setattr(usage, "sink", collected.append)
    return collected


def event():
    return NS(
        command=NS(qualified_name="ai status"),
        type=discord.InteractionType.application_command,
        guild_id=22,
        id=31,
        data={"option": "secret"},
        user=NS(id=88),
    )


def test_hybrid_single_terminal_and_replay(events):
    slash = event()
    ctx = NS(
        command=slash.command,
        interaction=slash,
        guild=NS(id=22),
        message=NS(id=42, content="secret"),
    )
    usage_commands.prefix(ctx)
    assert not events
    usage_commands.slash(slash, "ok")
    usage_commands.slash(slash, "ok")
    assert events[0].event_id == events[1].event_id
    usage_commands.prefix(ctx, commands.CheckFailure())
    assert events[-1].outcome == "denied" and events[-1].event_id == events[0].event_id
    ctx.interaction = None
    usage_commands.prefix(ctx)
    usage_commands.prefix(ctx, commands.BadArgument("secret"))
    assert [e.outcome for e in events[-2:]] == ["ok", "error"]
    assert events[-1].event_id != events[0].event_id
    usage_commands.prefix(ctx, commands.CommandNotFound("secret"))
    slash.type = discord.InteractionType.autocomplete
    usage_commands.slash(slash, "denied")
    assert len(events) == 5 and "secret" not in repr(events)


async def test_tree_early_refusal(events, monkeypatch):
    cog = BootstrapAccessCog(Mock())
    monkeypatch.setattr(cog, "_slash_decision", AsyncMock(return_value=False))
    assert not await cog._slash_access_check(event())
    assert [(e.feature, e.outcome) for e in events] == [("ai status", "denied")]


@pytest.mark.parametrize(
    "kind", [discord.InteractionType.component, discord.InteractionType.modal_submit]
)
async def test_router_hides_custom_ids_and_records_denials(events, monkeypatch, kind):
    interaction = event()
    interaction.guild_id = None
    interaction.type = kind
    interaction.data = {"custom_id": "testing:secret-id:123"}
    monkeypatch.setitem(
        interaction_router._handlers, "testing", AsyncMock(side_effect=PermissionError)
    )
    await interaction_router.dispatch(interaction)
    assert len(events) == 1 and events[0].outcome == "denied"
    assert events[0].kind == "interaction" and "secret" not in repr(events)


def request():
    return AIRequest(
        AIRequestContext(AITask.GENERAL_NL_ANSWER, AIScope.USER, guild_id=22),
        "secret prompt",
        {"text": "private"},
        tools=(AIToolSpec("lookup", "test", {"type": "object", "properties": {}}),),
    )


async def test_multihop_reported_zero_and_missing_usage(events):
    first = NS(
        content=[NS(type="tool_use", id="private", name="lookup", input={})],
        usage=NS(
            input_tokens=4,
            cache_read_input_tokens=0,
            cache_creation_input_tokens=7,
            output_tokens=2,
        ),
    )
    second = NS(content=[NS(type="text", text="private")])
    create = AsyncMock(side_effect=[first, second])
    with usage.bind(usage.discord_scope(12, 22)):
        await AnthropicProvider(client=NS(messages=NS(create=create))).execute(
            request(),
            model="claude-haiku-4-5",
            dispatch=AsyncMock(return_value="private"),
        )
    a, b = events
    assert a.root == b.root and a.event_id != b.event_id
    assert (a.fresh, a.cached, a.written, a.output, a.input_total) == (4, 0, 7, 2, 11)
    assert b.input_total is None and b.output is None
    assert "private" not in repr(events) and "secret" not in repr(events)


async def test_openai_breakdown_missing_details_timeout_rate_limit(events):
    reported = NS(
        prompt_tokens=31,
        prompt_tokens_details=NS(cached_tokens=20),
        completion_tokens=5,
    )
    partial = NS(prompt_tokens=9, completion_tokens=0)

    def answer(tokens):
        return NS(
            choices=[NS(message=NS(content="private", tool_calls=[]))], usage=tokens
        )

    error = RuntimeError("private")
    error.status_code = 429
    create = AsyncMock(
        side_effect=[answer(reported), answer(partial), asyncio.TimeoutError(), error]
    )
    provider = OpenAIProvider(client=NS(chat=NS(completions=NS(create=create))))
    for _ in range(2):
        await provider.execute(request(), model="gpt-5.4-mini")
    for exc in (asyncio.TimeoutError, RuntimeError):
        with pytest.raises(exc):
            await provider.execute(request(), model="gpt-5.4-mini")
    a, b, c, d = events
    assert (a.fresh, a.cached, a.written, a.input_total) == (11, 20, None, 31)
    assert b.fresh is None and b.cached is None and b.input_total == 9 and b.output == 0
    assert c.outcome == "timeout" and d.outcome == "limited" and d.fresh is None
    assert "private" not in repr(events)


async def test_upload_moderation_failure_is_still_one_call(events):
    api = OpenAIModerationProvider(
        client=NS(moderations=NS(create=AsyncMock(side_effect=RuntimeError("secret"))))
    )
    with pytest.raises(RuntimeError):
        await api.classify_image("https://secret.example/")
    assert [(e.feature, e.outcome) for e in events] == [("moderation.upload", "error")]
    assert "secret" not in repr(events)


def test_system_job_and_broken_sink(events, monkeypatch):
    youtube_diagnostics.record_purge(2, ok=True)
    assert events[0].actor == "system" and events[0].guild is None
    assert events[0].kind == "job"
    monkeypatch.setattr(usage, "sink", Mock(side_effect=RuntimeError))
    with usage.observe("provider", "youtube.metadata", provider="youtube"):
        pass
    with pytest.raises(ValueError):
        with usage.observe("provider", "youtube.metadata", provider="youtube"):
            raise ValueError


async def test_queue_retry_ambiguous_commit_drain_and_outage(events, monkeypatch):
    writer = usage_writer.Writer(capacity=1)
    usage.record("job", "thing")
    writer.offer(events[0])
    writer.offer(events[0])
    assert len(writer.pending) == 1 and writer.dropped == 1
    write = AsyncMock(side_effect=[TimeoutError(), None])
    monkeypatch.setattr(usage_writer.db, "insert", write)
    await writer.flush()
    assert writer.pending and writer.failures == 1
    await writer.flush()
    assert write.await_args_list[0] == write.await_args_list[1] and not writer.pending
    writer.offer(events[0])
    write.side_effect = RuntimeError("private")
    for _ in range(3):
        await writer.flush()
    assert writer.dropped == 2 and not writer.pending
    writer.offer(events[0])
    write.side_effect = None
    await writer.close()
    assert write.await_args.args[0] == [astuple(events[0])] and not writer.pending


async def test_sustained_limits_and_loss_use_existing_findings(events, monkeypatch):
    writer = usage_writer.Writer(capacity=3)
    for _ in range(4):
        usage.record("provider", "youtube.metadata", "limited", provider="youtube")
        writer.offer(events[-1])
    record = AsyncMock(return_value=2)
    monkeypatch.setattr(usage_writer.health_findings_service, "record_findings", record)
    monkeypatch.setattr(usage_writer.db, "prune", AsyncMock())
    await writer.maintain()
    await writer.maintain()
    assert record.await_count == 1
    assert {f.fingerprint for f in record.await_args.args[0].findings} == {
        "usage.coverage",
        "usage.limited.youtube",
    }


def test_utc_boundary():
    local = datetime(2027, 1, 1, 0, 1, tzinfo=timezone(timedelta(hours=8)))
    assert usage_writer.midnight(local) == datetime(2026, 12, 31, tzinfo=timezone.utc)


def test_stage_buckets_are_bounded_and_do_not_mix_days_or_servers(events):
    from dataclasses import replace

    writer = usage_writer.Writer()
    usage.record("stage", "moderation", "blocked")
    day = datetime(2026, 12, 24, tzinfo=timezone.utc)
    for _ in range(300):
        writer.offer(replace(events[0], occurred=day, guild=1))
    writer.offer(replace(events[0], occurred=day, guild=2))
    writer.offer(replace(events[0], occurred=day - timedelta(seconds=1), guild=1))
    assert len(writer.stages) == 3
    writer.finish_minutes(day)
    assert len(writer.pending) == 1
    writer.finish_minutes()
    assert [event.count for event in writer.pending] == [1, 300, 1]


def text_receipt(report, **changes):
    row = dict(
        kind="provider",
        feature="text.general",
        outcome="ok",
        provider="anthropic",
        model="claude-haiku-5-5",
        n=1,
        first_at=report.start,
        last_at=report.start,
        slowest_ms=None,
        tenths=None,
        fresh=99_980,
        cached=15,
        written=5,
        output=10,
        input_total=100_000,
    )
    report.add({**row, **changes})


def test_price_each_haiku_hop_by_all_prompt_tokens_before_summing():
    r = usage_service.Report(1, datetime.now(timezone.utc), False)
    text_receipt(
        r,
        n=2,
        min_input=100_000,
        max_input=100_000,
        input_total=200_000,
        fresh=199_960,
        cached=30,
        written=10,
        output=20,
    )
    text_receipt(r, input_total=100_001, written=6)
    assert r.priced_calls == r.text_calls == 3
    assert r.tokens["input_total"] == 300_001
    assert r.estimated_nano_usd == (
        2 * (99_980 * 100 + 15 * 10 + 5 * 125 + 10 * 500)
        + 99_980 * 500
        + 15 * 50
        + 6 * 625
        + 10 * 2500
    )


def test_leave_mixed_or_unknown_tier_and_inconsistent_receipts_unpriced():
    r = usage_service.Report(1, datetime.now(timezone.utc), False)
    text_receipt(r, n=2)
    text_receipt(
        r, n=2, min_input=99_999, max_input=100_001, input_total=200_000, fresh=199_980
    )
    text_receipt(r, model="unknown")
    text_receipt(r, fresh=1_000_000, input_total=1_000_020)
    text_receipt(r, prompt_band=-1, written=None)
    text_receipt(r, cached=16)
    assert r.priced_calls == r.estimated_nano_usd == 0
    assert (r.incomplete, r.text_calls) == (1, 8)


def test_sol_tiers_and_text_budget_events_are_not_image_or_provider_calls():
    r = usage_service.Report(1, datetime.now(timezone.utc), False)
    for extra in (0, 1):
        text_receipt(
            r,
            provider="openai",
            model="gpt-6.2-sol",
            fresh=271_980,
            input_total=272_000 + extra,
            written=5 + extra,
        )
    assert r.estimated_nano_usd == (
        271_980 * 2000
        + 15 * 100
        + 5 * 2500
        + 10 * 10_000
        + 271_980 * 4000
        + 15 * 200
        + 6 * 5000
        + 10 * 15_000
    )
    text_receipt(r, provider="openai", model="gpt-6.2-sol", written=None, fresh=99_985)
    text_receipt(r, kind="budget", feature="ai.text.reserve", outcome="denied")
    text_receipt(r, kind="budget", feature="ai.text.settled")
    assert r.priced_calls == 2 and r.text_calls == r.providers.total() == 3
    assert r.text_budget.total() == 2
    assert not r.images and not r.tasks

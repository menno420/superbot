"""Exercise the actual SDK boundaries without live billing."""

import asyncio
import json
from dataclasses import replace
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from core.runtime.ai import funding
from core.runtime.ai.contracts import (
    AIRequest,
    AIRequestContext,
    AIScope,
    AITask,
    AIToolBudget,
    AIToolSpec,
)
from core.runtime.ai.providers.anthropic_provider import AnthropicProvider
from core.runtime.ai.providers.openai_provider import OpenAIProvider
from core.runtime.ai.routing import ModelPolicyError


@pytest.fixture
def ledger(monkeypatch):
    monkeypatch.setenv("AI_OPENAI_FUNDING_PERIOD", str(uuid4()))
    monkeypatch.setenv("AI_ANTHROPIC_FUNDING_PERIOD", str(uuid4()))
    monkeypatch.setattr(funding.ledger, "reserve", AsyncMock(return_value=True))
    monkeypatch.setattr(funding.ledger, "transition", AsyncMock(return_value=True))
    return funding.ledger


def request():
    return AIRequest(
        AIRequestContext(
            AITask.GENERAL_NL_ANSWER,
            AIScope.USER,
            guild_id=101,
            actor_id=202,
            correlation_id="synthetic",
        ),
        "system",
        {},
        tools=(AIToolSpec("lookup", "lookup", {"type": "object"}),),
    )


def client():
    sdk = MagicMock()
    sdk.with_options.return_value = sdk
    return sdk


def usage(**counts):
    return Obj(**counts, model_dump=lambda: counts)


def claude(*blocks):
    return Obj(
        model="claude-haiku-5-5",
        content=list(blocks),
        stop_reason="tool_use"
        if any(getattr(b, "type", None) == "tool_use" for b in blocks)
        else "end_turn",
        usage=usage(
            input_tokens=10,
            output_tokens=5,
            cache_read_input_tokens=20,
            cache_creation_input_tokens=15,
        ),
    )


async def test_two_hops_two_holds_and_no_sdk_retries(ledger):
    sdk = client()
    sdk.messages.create = AsyncMock(
        side_effect=[
            claude(Obj(type="tool_use", name="lookup", id="first", input={})),
            claude(Obj(type="text", text="done")),
        ]
    )
    dispatch = AsyncMock(return_value="result")
    result = await AnthropicProvider(client=sdk).execute(
        request(), model="claude-haiku-5-5", dispatch=dispatch
    )
    assert result == "done"
    sdk.with_options.assert_called_once_with(max_retries=0)
    assert all(
        c.kwargs["thinking"] == {"type": "disabled"}
        for c in sdk.messages.create.await_args_list
    )
    first, second = [c.args[0] for c in ledger.reserve.await_args_list]
    assert first.task == second.task
    assert first.key != second.key
    assert first.source == "anthropic"
    assert [c.args for c in ledger.transition.await_args_list] == [
        (first, "submitted"),
        (first, "settled", 6),
        (second, "submitted"),
        (second, "settled", 6),
    ]


@pytest.mark.parametrize("name", ["hidden", "lookup"])
async def test_hidden_and_duplicate_tools_never_execute(ledger, name):
    sdk = client()
    block = Obj(type="tool_use", name=name, id="first", input={})
    sdk.messages.create = AsyncMock(return_value=claude(block, block))
    dispatch = AsyncMock()
    with pytest.raises(ModelPolicyError):
        await AnthropicProvider(client=sdk).execute(
            request(), model="claude-haiku-5-5", dispatch=dispatch
        )
    dispatch.assert_not_awaited()
    assert ledger.transition.await_args.args[1] == "settled"


@pytest.mark.parametrize("model", ["gpt-6-luna", "gpt-6.2-sol"])
async def test_gpt_cache_write_read_reasoning_and_tier(ledger, model):
    sdk = client()
    detail = {"cached_tokens": 400, "cache_write_tokens": 300}
    if model == "gpt-6-luna":
        result = Obj(
            model=model,
            usage=usage(
                prompt_tokens=1000, prompt_tokens_details=detail, completion_tokens=10
            ),
            choices=[
                Obj(message=Obj(content="ok", tool_calls=[]), finish_reason="stop")
            ],
        )
        create = sdk.chat.completions.create = AsyncMock(return_value=result)
        expected = 77
    else:
        result = Obj(
            model=model,
            usage=usage(
                input_tokens=1000,
                input_tokens_details=detail,
                output_tokens=10,
                output_tokens_details={"reasoning_tokens": 8},
            ),
            output=[Obj(type="message", content=[Obj(type="output_text", text="ok")])],
            status="completed",
        )
        create = sdk.responses.create = AsyncMock(return_value=result)
        expected = 1490
    assert await OpenAIProvider(client=sdk).execute(request(), model=model) == "ok"
    assert create.await_args.kwargs["service_tier"] == "default"
    assert ledger.reserve.await_args.args[0].source == "openai_promo"
    assert ledger.transition.await_args.args[1:] == ("settled", expected)


@pytest.mark.parametrize("error", [asyncio.CancelledError, TimeoutError, None])
async def test_uncertain_does_not_release(ledger, error):
    sdk = client()
    sdk.chat.completions.create = AsyncMock(
        side_effect=error, return_value=Obj(model="gpt-6-luna", usage=None)
    )
    with pytest.raises(
        asyncio.CancelledError if error is asyncio.CancelledError else ModelPolicyError
    ):
        await OpenAIProvider(client=sdk).execute(request(), model="gpt-6-luna")
    assert [c.args[1] for c in ledger.transition.await_args_list] == [
        "submitted",
        "uncertain",
    ]


async def test_no_submit_when_reserve_or_transition_failed(ledger, monkeypatch):
    sdk = client()
    sdk.chat.completions.create = AsyncMock()
    provider = OpenAIProvider(client=sdk)
    ledger.reserve.return_value = False
    with pytest.raises(ModelPolicyError):
        await provider.execute(request(), model="gpt-6-luna")
    first = ledger.reserve.await_args.args[0]
    ledger.reserve.return_value = True
    ledger.transition.return_value = False
    with pytest.raises(ModelPolicyError):
        await provider.execute(request(), model="gpt-6-luna")
    assert ledger.reserve.await_args.args[0] == first
    assert ledger.transition.await_args.args[1] == "released"
    monkeypatch.delenv("AI_OPENAI_FUNDING_PERIOD")
    with pytest.raises(ModelPolicyError):
        await provider.execute(request(), model="gpt-6-luna")
    sdk.chat.completions.create.assert_not_awaited()


@pytest.mark.parametrize("case", ["total", "audio", "model", "cache"])
async def test_unverifiable_usage_preserves_hold(ledger, case):
    sdk = client()
    result = Obj(
        model="wrong" if case == "model" else "gpt-6-luna",
        usage=usage(
            prompt_tokens=20,
            prompt_tokens_details={
                "cached_tokens": 0,
                "cache_write_tokens": 1,
                "audio_tokens": int(case == "audio"),
                "cache_write_tokens_details": {
                    "ttl_30m_tokens": 1,
                    "ttl_12h_tokens": int(case == "cache"),
                },
            },
            completion_tokens=5,
            total_tokens=26 if case == "total" else 25,
        ),
    )
    sdk.chat.completions.create = AsyncMock(return_value=result)
    with pytest.raises(ModelPolicyError, match="funding_unresolved"):
        await OpenAIProvider(client=sdk).execute(request(), model="gpt-6-luna")
    assert [c.args[1] for c in ledger.transition.await_args_list] == [
        "submitted",
        "uncertain",
    ]


@pytest.mark.parametrize("provider", ["anthropic", "gpt-6-luna", "gpt-5.4-mini"])
@pytest.mark.parametrize(
    "case", ["extra", "type", "range", "items", "enum", "truncated", "budget", "replay"]
)
async def test_invalid_batch_cannot_partially_dispatch(provider, case):
    schema = {
        "type": "object",
        "properties": {
            "n": {"type": "integer", "minimum": 1, "maximum": 10},
            "kind": {"type": "string", "enum": ["first", "last"]},
            "ids": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["n"],
        "additionalProperties": False,
    }
    req = replace(
        request(),
        tools=(AIToolSpec("lookup", "lookup", schema),),
        tool_budget=AIToolBudget(max_calls=1 if case == "budget" else 2),
    )
    args = {
        "n": 2,
        **{
            "extra": {"other": 1},
            "type": {"n": True},
            "range": {"n": 11},
            "items": {"ids": [1]},
            "enum": {"kind": "other"},
        }.get(case, {}),
    }
    pairs = [("first", {"n": 1}), ("first" if case == "replay" else "second", args)]
    sdk = client()
    dispatch = AsyncMock()
    if provider == "anthropic":
        blocks = [
            Obj(type="tool_use", name="lookup", id=key, input=data)
            for key, data in pairs
        ]
        reason = "max_tokens" if case == "truncated" else "tool_use"
        sdk.messages.create = AsyncMock(
            return_value=Obj(content=blocks, stop_reason=reason)
        )
        run = AnthropicProvider(client=sdk).execute(
            req, model="claude-haiku-5-5", dispatch=dispatch
        )
    else:
        calls = [
            Obj(id=key, function=Obj(name="lookup", arguments=json.dumps(data)))
            for key, data in pairs
        ]
        reason = "length" if case == "truncated" else "tool_calls"
        choice = Obj(message=Obj(tool_calls=calls), finish_reason=reason)
        sdk.chat.completions.create = AsyncMock(return_value=Obj(choices=[choice]))
        run = OpenAIProvider(client=sdk).execute(req, model=provider, dispatch=dispatch)
    with pytest.raises(ModelPolicyError):
        await run
    dispatch.assert_not_awaited()


@pytest.mark.parametrize(
    "changes",
    [
        {"guild_id": None},
        {"actor_id": 0},
        {"actor_id": True},
        {"correlation_id": None},
        {"correlation_id": " "},
    ],
)
def test_funded_dispatch_requires_stable_identity(ledger, changes):
    req = request()
    with pytest.raises(ModelPolicyError, match="funding_unavailable"):
        funding.TextBilling(
            replace(req, context=replace(req.context, **changes)), "openai"
        )
    ledger.reserve.assert_not_called()


def test_reroute_keeps_event_identity_and_rotates_period_keys(ledger, monkeypatch):
    req = request()
    original = funding.TextBilling(req, "openai")
    other = replace(req, context=replace(req.context, task=AITask.HELP_ANSWER))
    assert funding.TextBilling(other, "openai").task == original.task
    monkeypatch.setenv("AI_OPENAI_FUNDING_PERIOD", str(uuid4()))
    next_period = funding.TextBilling(req, "openai")
    assert next_period.task == original.task
    assert next_period.actor_key != original.actor_key
    assert next_period.guild_key != original.guild_key


async def test_denied_second_hop_cannot_dispatch_or_release_first_settlement(ledger):
    sdk = client()
    sdk.messages.create = AsyncMock(
        return_value=claude(Obj(type="tool_use", name="lookup", id="first", input={}))
    )
    ledger.reserve.side_effect = [True, False]
    with pytest.raises(ModelPolicyError, match="funding_unavailable"):
        await AnthropicProvider(client=sdk).execute(
            request(),
            model="claude-haiku-5-5",
            dispatch=AsyncMock(return_value="result"),
        )
    sdk.messages.create.assert_awaited_once()
    assert [c.args[1] for c in ledger.transition.await_args_list] == [
        "submitted",
        "settled",
    ]


async def test_unpriced_model_never_submits(ledger):
    create = AsyncMock()
    with pytest.raises(ModelPolicyError, match="funding_unavailable"):
        async with funding.TextBilling(request(), "openai").observed_submission(
            0, create, {"model": "unknown", "max_output_tokens": 30}
        ):
            pytest.fail("unpriced model was sent")
    ledger.reserve.assert_not_awaited()
    create.assert_not_awaited()


async def test_usage_meter_separates_budget_denial_and_actual_rate_limit(
    ledger, monkeypatch
):
    events = []
    monkeypatch.setattr(funding.meter, "sink", events.append)
    sdk = client()
    error = RuntimeError("private response")
    error.status_code = 429
    sdk.messages.create = AsyncMock(side_effect=error)
    provider = AnthropicProvider(client=sdk)
    ledger.reserve.side_effect = [False, True]
    for reason in ("funding_unavailable", "funding_unresolved"):
        with pytest.raises(ModelPolicyError, match=reason):
            await provider.execute(request(), model="claude-haiku-5-5")
    sdk.messages.create.assert_awaited_once()
    assert [(e.kind, e.outcome) for e in events] == [
        ("budget", "denied"),
        ("provider", "limited"),
        ("budget", "error"),
    ]
    assert "private response" not in repr(events)


async def test_ledger_outage_after_response_keeps_submitted_hold(ledger):
    sdk = client()
    sdk.messages.create = AsyncMock(return_value=claude(Obj(type="text", text="done")))
    ledger.transition.side_effect = [
        True,
        RuntimeError("storage unavailable"),
        RuntimeError("still down"),
    ]
    with pytest.raises(ModelPolicyError, match="funding_unresolved"):
        await AnthropicProvider(client=sdk).execute(request(), model="claude-haiku-5-5")
    assert [c.args[1] for c in ledger.transition.await_args_list] == [
        "submitted",
        "settled",
        "uncertain",
    ]
    sdk.messages.create.assert_awaited_once()


async def test_unpriced_inference_region_keeps_hold(ledger):
    sdk = client()
    reply = claude(Obj(type="text", text="ok"))
    reply.usage = usage(**reply.usage.model_dump(), inference_geo="us")
    sdk.messages.create = AsyncMock(return_value=reply)
    with pytest.raises(ModelPolicyError, match="funding_unresolved"):
        await AnthropicProvider(client=sdk).execute(request(), model="claude-haiku-5-5")
    assert [c.args[1] for c in ledger.transition.await_args_list] == [
        "submitted",
        "uncertain",
    ]


@pytest.mark.parametrize(
    ("provider", "model", "boundary", "window", "short", "long"),
    [
        (
            "openai",
            "gpt-6-luna",
            272000,
            1050000,
            (100, 10, 125, 500),
            (200, 20, 250, 750),
        ),
        (
            "openai",
            "gpt-6.1-terra",
            272000,
            1050000,
            (1000, 50, 1250, 5000),
            (2000, 100, 2500, 7500),
        ),
        (
            "openai",
            "gpt-6.2-sol",
            272000,
            1050000,
            (2000, 100, 2500, 10000),
            (4000, 200, 5000, 15000),
        ),
        (
            "openai",
            "gpt-6.3-astra",
            272000,
            1050000,
            (8000, 400, 10000, 40000),
            (16000, 800, 20000, 60000),
        ),
        (
            "anthropic",
            "claude-haiku-5-5",
            100000,
            1000000,
            (100, 10, 125, 500),
            (500, 50, 625, 2500),
        ),
    ],
)
def test_whole_request_tier_and_worst_case_bound(
    provider, model, boundary, window, short, long
):
    from core.runtime.ai.pricing import Units, quote, text_ceiling

    for extra, rates in [(0, short), (1, long)]:
        units = Units(boundary - 3000, 2000, 1000 + extra, 128, reasoning=99)
        expected = (
            (boundary - 3000) * rates[0]
            + 2000 * rates[1]
            + (1000 + extra) * rates[2]
            + 128 * rates[3]
            + 999
        ) // 1000
        assert quote(provider, model, units) == expected
        assert expected <= text_ceiling(provider, model, 128)
    assert quote(provider, model, Units(0, 0, window, 128)) == text_ceiling(
        provider, model, 128
    )
    assert quote(provider, model, Units(window, 1, 0, 1)) is None


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_cache_lifetime_receipt_must_match_known_writes(provider):
    if provider == "openai":
        name = "ttl_30m_tokens"
        detail = {}
        receipt = {
            "input_tokens": 30,
            "input_tokens_details": {
                "cached_tokens": 0,
                "cache_write_tokens": 15,
                "cache_write_tokens_details": detail,
            },
            "output_tokens": 5,
        }
    else:
        name = "ephemeral_5m_input_tokens"
        detail = {}
        receipt = {**claude().usage.model_dump(), "cache_creation": detail}
    detail.update({name: 15, "other_lifetime": 0})
    assert funding.usage_units(provider, receipt).write == 15
    for invalid in ({}, {name: 14}, {name: 15, "other_lifetime": 1}, {name: 15.0}):
        detail.clear()
        detail.update(invalid)
        with pytest.raises(ValueError, match="cache lifetime"):
            funding.usage_units(provider, receipt)


@pytest.mark.parametrize("change", ["new_gate", "cutoff"])
async def test_ungated_continuation_rechecks_authorization(monkeypatch, change):
    for key in ("AI_OPENAI_FUNDING_PERIOD", "AI_ANTHROPIC_FUNDING_PERIOD"):
        monkeypatch.delenv(key, raising=False)
    billing = funding.TextBilling(request(), "openai")
    create = AsyncMock()
    args = {"model": "gpt-4o-mini"}
    monkeypatch.setattr(funding, "retired", lambda *_: False)
    async with billing.observed_submission(0, create, args):
        pass
    if change == "new_gate":
        monkeypatch.setenv("AI_ANTHROPIC_FUNDING_PERIOD", "")
    else:
        monkeypatch.setattr(funding, "retired", lambda *_: True)
    with pytest.raises(ModelPolicyError, match="funding_unavailable|model_retired"):
        async with billing.observed_submission(1, create, args):
            pytest.fail("unapproved continuation")
    create.assert_awaited_once()


@pytest.mark.parametrize("change", ["rotation", "removed", "cutoff"])
async def test_submission_rechecks_after_reservation(ledger, monkeypatch, change):
    async def transition(attempt, state):
        if state == "submitted":
            if change == "rotation":
                monkeypatch.setenv("AI_OPENAI_FUNDING_PERIOD", str(uuid4()))
            elif change == "removed":
                monkeypatch.delenv("AI_OPENAI_FUNDING_PERIOD")
            else:
                monkeypatch.setattr(funding, "retired", lambda *_: True)
        return True

    ledger.transition.side_effect = transition
    events = []
    monkeypatch.setattr(funding.meter, "sink", events.append)
    create = AsyncMock()
    with pytest.raises(ModelPolicyError, match="funding_unresolved"):
        async with funding.TextBilling(request(), "openai").observed_submission(
            0, create, {"model": "gpt-6-luna", "max_completion_tokens": 64}
        ):
            pytest.fail("unexpected submission")
    create.assert_not_awaited()
    assert [c.args[1] for c in ledger.transition.await_args_list] == [
        "submitted",
        "uncertain",
    ]
    assert all(event.kind != "provider" for event in events)

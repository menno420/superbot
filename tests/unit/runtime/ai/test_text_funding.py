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
            AITask.GENERAL_NL_ANSWER, AIScope.USER, correlation_id="synthetic"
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
                "cache_write_tokens_details": {"ttl_12h_tokens": int(case == "cache")},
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


@pytest.mark.parametrize("provider", ["anthropic", "gpt-6-luna", "gpt-4o-mini"])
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

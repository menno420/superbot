"""OpenAIProvider unit tests.

The provider is the only module that imports the OpenAI SDK
directly. These tests inject a duck-typed client (``MagicMock``
shaped like ``AsyncOpenAI``) and verify:

* The provider passes the schema to ``chat.completions.create``
  when ``AIResponseMode.JSON`` is requested.
* It falls back to ``response_format={"type": "json_object"}``
  when no schema is provided.
* It raises :class:`ProviderUnavailableError` when no client and no API
  key are available.
* It extracts the assistant message text correctly.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from core.runtime.ai.contracts import (
    AIRequest,
    AIRequestContext,
    AIResponseMode,
    AIScope,
    AITask,
    AIToolSpec,
)
from core.runtime.ai.providers.base import ProviderUnavailableError
from core.runtime.ai.providers.openai_provider import OpenAIProvider


def _response(content: str | None) -> MagicMock:
    message = MagicMock()
    message.content = content
    choice = MagicMock()
    choice.message = message
    response = MagicMock()
    response.choices = [choice] if content is not None else []
    return response


def _make_request(
    *,
    mode: AIResponseMode = AIResponseMode.JSON,
    response_schema: dict | None = None,
) -> AIRequest:
    return AIRequest(
        context=AIRequestContext(
            task=AITask.SETUP_SUGGEST,
            scope=AIScope.ADMIN,
            source="test",
        ),
        system_prompt="system",
        payload={"hello": "world"},
        mode=mode,
        response_schema=response_schema,
    )


@pytest.mark.asyncio
async def test_provider_uses_json_schema_when_provided():
    client = MagicMock()
    client.with_options.return_value = client
    client.chat = MagicMock()
    client.chat.completions = MagicMock()
    client.chat.completions.create = AsyncMock(
        return_value=_response('{"ok": true}'),
    )
    provider = OpenAIProvider(client=client)

    schema = {"name": "Recs", "schema": {"type": "object"}, "strict": True}
    request = _make_request(response_schema=schema)
    out = await provider.execute(request, model="gpt-test")

    assert out == '{"ok": true}'
    call_kwargs = client.chat.completions.create.await_args.kwargs
    assert call_kwargs["model"] == "gpt-test"
    assert call_kwargs["response_format"] == {
        "type": "json_schema",
        "json_schema": schema,
    }


@pytest.mark.asyncio
async def test_provider_falls_back_to_json_object_without_schema():
    client = MagicMock()
    client.with_options.return_value = client
    client.chat = MagicMock()
    client.chat.completions = MagicMock()
    client.chat.completions.create = AsyncMock(
        return_value=_response('{"ok": true}'),
    )
    provider = OpenAIProvider(client=client)

    out = await provider.execute(_make_request(), model="gpt-test")
    assert out == '{"ok": true}'
    call_kwargs = client.chat.completions.create.await_args.kwargs
    assert call_kwargs["response_format"] == {"type": "json_object"}


@pytest.mark.asyncio
async def test_provider_text_mode_omits_response_format():
    client = MagicMock()
    client.with_options.return_value = client
    client.chat = MagicMock()
    client.chat.completions = MagicMock()
    client.chat.completions.create = AsyncMock(
        return_value=_response("plain text"),
    )
    provider = OpenAIProvider(client=client)

    out = await provider.execute(
        _make_request(mode=AIResponseMode.TEXT),
        model="gpt-test",
    )
    assert out == "plain text"
    call_kwargs = client.chat.completions.create.await_args.kwargs
    assert "response_format" not in call_kwargs


@pytest.mark.asyncio
async def test_provider_raises_provider_unavailable_without_api_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    provider = OpenAIProvider()  # no client, no api_key

    with pytest.raises(ProviderUnavailableError):
        await provider.execute(_make_request(), model="gpt-test")


@pytest.mark.asyncio
async def test_provider_raises_on_empty_choices():
    client = MagicMock()
    client.with_options.return_value = client
    client.chat = MagicMock()
    client.chat.completions = MagicMock()
    client.chat.completions.create = AsyncMock(return_value=_response(None))
    provider = OpenAIProvider(client=client)

    with pytest.raises(RuntimeError, match="empty response"):
        await provider.execute(_make_request(), model="gpt-test")


async def test_retired_direct_request_stops_before_client(monkeypatch):
    from datetime import datetime, timezone

    from core.runtime.ai import routing

    monkeypatch.setattr(
        routing, "_OPENAI_CUTOFF", datetime.min.replace(tzinfo=timezone.utc)
    )
    client = MagicMock()
    with pytest.raises(routing.ModelPolicyError):
        await OpenAIProvider(client=client).execute(
            _make_request(), model="gpt-4o-mini"
        )
    assert not client.mock_calls


async def test_model_rejection_is_terminal_without_hidden_retries():
    from dataclasses import replace

    from core.runtime.ai.routing import ModelPolicyError

    request = _make_request()
    request = replace(
        request, context=replace(request.context, task=AITask.HELP_ANSWER)
    )
    client = MagicMock(max_retries=2)
    rejection = RuntimeError()
    rejection.status_code = 404
    sdk = client.with_options.return_value
    sdk.chat.completions.create = AsyncMock(side_effect=rejection)
    with pytest.raises(ModelPolicyError):
        await OpenAIProvider(client=client).execute(request, model="gpt-test")
    client.with_options.assert_called_once_with(max_retries=0)
    sdk.chat.completions.create.assert_awaited_once()


def _luna_turn(*calls):
    return SimpleNamespace(
        model="gpt-6-luna",
        choices=[
            SimpleNamespace(
                finish_reason="tool_calls" if calls else "stop",
                message=SimpleNamespace(
                    content=None if calls else '{"ok": true}',
                    tool_calls=list(calls) or None,
                ),
            )
        ],
        usage=SimpleNamespace(
            prompt_tokens=15,
            prompt_tokens_details=SimpleNamespace(cached_tokens=4, cache_write_tokens=3),
            completion_tokens=8,
        ),
    )


def _luna_tool(key="call-1", arguments='{"item": "boat"}'):
    return SimpleNamespace(
        id=key,
        type="function",
        function=SimpleNamespace(name="lookup", arguments=arguments),
    )


def _luna_request():
    from dataclasses import replace

    request = _make_request(mode=AIResponseMode.TEXT)
    schema = {
        "type": "object",
        "properties": {"item": {"type": "string"}},
        "required": ["item"],
        "additionalProperties": False,
    }
    return replace(
        request,
        context=replace(request.context, task=AITask.HELP_ANSWER),
        tools=(AIToolSpec(name="lookup", description="Find", parameters=schema),),
    )


async def test_luna_chat_tools_and_disjoint_usage(monkeypatch):
    from core.runtime import usage

    calls = MagicMock()
    monkeypatch.setattr(usage, "record", calls)
    client = MagicMock(max_retries=0)
    create = AsyncMock(side_effect=[_luna_turn(_luna_tool()), _luna_turn()])
    client.chat.completions.create = create
    dispatch = AsyncMock(return_value="found")
    request = _luna_request()
    result = await OpenAIProvider(client=client).execute(
        request, model="gpt-6-luna", dispatch=dispatch
    )
    assert result == '{"ok": true}'
    dispatch.assert_awaited_once_with("lookup", {"item": "boat"})
    assert create.await_count == calls.call_count == 2
    for call in create.await_args_list:
        args = call.kwargs
        assert args["model"] == "gpt-6-luna"
        assert args["store"] is False
        assert args["reasoning_effort"] == "none"
        assert args["max_completion_tokens"] == request.max_output_tokens
        assert "max_tokens" not in args
    for call in calls.call_args_list:
        assert call.kwargs["model"] == "gpt-6-luna"
        assert call.kwargs["input_total"] == 15
        assert call.kwargs["fresh"] == 8
        assert call.kwargs["cached"] == 4
        assert call.kwargs["written"] == 3
        assert call.kwargs["output"] == 8
    messages = create.await_args_list[-1].kwargs["messages"]
    assert messages[-2]["tool_calls"][0]["id"] == "call-1"
    assert messages[-1]["tool_call_id"] == "call-1"
    assert messages[-1]["content"].startswith("found")
    assert not client.responses.mock_calls


@pytest.mark.parametrize("case", ["missing", "unknown_ttl", "tier"])
async def test_luna_strict_schema_incomplete_cost(monkeypatch, case):
    from core.runtime import usage

    turn = _luna_turn()
    detail = turn.usage.prompt_tokens_details
    if case == "missing":
        del detail.cache_write_tokens
    elif case == "unknown_ttl":
        detail.cache_write_tokens_details = {"other": 3}
    else:
        turn.service_tier = "priority"
    observed = MagicMock()
    monkeypatch.setattr(usage, "record", observed)
    client = MagicMock()
    client.with_options.return_value = client
    create = AsyncMock(return_value=turn)
    client.chat.completions.create = create
    schema = {"name": "reply", "strict": True, "schema": {"type": "object"}}
    await OpenAIProvider(client=client).execute(
        _make_request(response_schema=schema), model="gpt-6-luna"
    )
    client.with_options.assert_called_once_with(max_retries=0)
    assert create.await_args.kwargs["response_format"]["json_schema"] == schema
    assert observed.call_args.kwargs["fresh"] is None


@pytest.mark.parametrize("case", ["identity", "refusal", "length", "duplicate", "bad_args"])
async def test_luna_rejects_entire_tool_batch(case):
    from core.runtime.ai.routing import ModelPolicyError

    turn = _luna_turn(_luna_tool(), _luna_tool("call-2"))
    if case == "identity":
        turn.model = "other"
    elif case == "refusal":
        turn.choices[0].message.refusal = "denied"
    elif case == "length":
        turn.choices[0].finish_reason = "length"
    elif case == "duplicate":
        turn.choices[0].message.tool_calls[1].id = "call-1"
    else:
        turn.choices[0].message.tool_calls[1].function.arguments = '{"item":"one","item":"two"}'
    client = MagicMock(max_retries=0)
    client.chat.completions.create = AsyncMock(return_value=turn)
    dispatch = AsyncMock()
    with pytest.raises(ModelPolicyError):
        await OpenAIProvider(client=client).execute(
            _luna_request(), model="gpt-6-luna", dispatch=dispatch
        )
    dispatch.assert_not_awaited()
    client.chat.completions.create.assert_awaited_once()


@pytest.mark.parametrize("task", [AITask.PORTRAIT_CHECK, AITask.IMAGE_FIGHT_CHECK])
async def test_luna_transport_does_not_change_defaults_or_classifiers(task):
    from dataclasses import replace

    from core.runtime.ai.routing import ModelPolicyError, default_model_for

    assert all(default_model_for("openai", key) != "gpt-6-luna" for key in AITask)
    request = _make_request()
    request = replace(request, context=replace(request.context, task=task))
    client = MagicMock()
    with pytest.raises(ModelPolicyError):
        await OpenAIProvider(client=client).execute(request, model="gpt-6-luna")
    assert not client.mock_calls


def test_luna_standard_estimate_does_not_blend_tiers():
    from services.usage_service import _text_estimate

    row = dict(
        provider="openai", model="gpt-6-luna", n=1, input_total=272000,
        fresh=271993, cached=4, written=3, output=8,
    )
    assert _text_estimate(row) == 271993 * 100 + 4 * 10 + 3 * 125 + 8 * 500
    row.update(input_total=272001, fresh=271994)
    assert _text_estimate(row) == 271994 * 200 + 4 * 20 + 3 * 250 + 8 * 750
    row.update(n=2, min_input=272000, max_input=272001)
    assert _text_estimate(row) is None

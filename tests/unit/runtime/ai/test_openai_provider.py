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

from unittest.mock import AsyncMock, MagicMock

import pytest

from core.runtime.ai.contracts import (
    AIRequest,
    AIRequestContext,
    AIResponseMode,
    AIScope,
    AITask,
)
from core.runtime.ai.providers.base import ProviderUnavailableError
from core.runtime.ai.providers.openai_provider import OpenAIProvider


def _response(content: str | None) -> MagicMock:
    message = MagicMock()
    message.content = content
    message.refusal = None
    message.function_call = None
    message.tool_calls = []
    choice = MagicMock()
    choice.message = message
    choice.finish_reason = "stop"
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
    out = await provider.execute(request, model="gpt-5.4-mini")

    assert out == '{"ok": true}'
    call_kwargs = client.chat.completions.create.await_args.kwargs
    assert call_kwargs["model"] == "gpt-5.4-mini"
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

    out = await provider.execute(_make_request(), model="gpt-5.4-mini")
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
        model="gpt-5.4-mini",
    )
    assert out == "plain text"
    call_kwargs = client.chat.completions.create.await_args.kwargs
    assert "response_format" not in call_kwargs


@pytest.mark.asyncio
async def test_provider_raises_provider_unavailable_without_api_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    provider = OpenAIProvider()  # no client, no api_key

    with pytest.raises(ProviderUnavailableError):
        await provider.execute(_make_request(), model="gpt-5.4-mini")


@pytest.mark.asyncio
async def test_provider_raises_on_empty_choices():
    client = MagicMock()
    client.with_options.return_value = client
    client.chat = MagicMock()
    client.chat.completions = MagicMock()
    client.chat.completions.create = AsyncMock(return_value=_response(None))
    provider = OpenAIProvider(client=client)

    with pytest.raises(RuntimeError, match="empty response"):
        await provider.execute(_make_request(), model="gpt-5.4-mini")


def test_retirement_exact_day_and_aliases():
    from datetime import date
    from core.runtime.ai.routing import retired

    for name in ("gpt-4o-mini", "gpt-4o-mini-2024-07-18"):
        assert not retired("openai", name, date(2027, 1, 13))
        assert retired("openai", name, date(2027, 1, 14))
        assert retired("openai", f" {name.upper()} ", date(2027, 1, 14))
    assert not retired("openai", "gpt-6-luna", date(2027, 1, 14))


@pytest.mark.asyncio
async def test_responses_round_trip_without_hosted_state():
    from dataclasses import replace
    from types import SimpleNamespace as NS
    from core.runtime.ai.contracts import AIImage, AIToolSpec

    client = MagicMock()
    client.with_options.return_value = client
    call = NS(type="function_call", call_id="abc", name="lookup", arguments='{"n":1}')
    msg = NS(type="message", content=[NS(type="output_text", text='{"ok":true}')])
    client.responses.create = AsyncMock(
        side_effect=[
            NS(
                status="completed",
                output=[NS(type="reasoning", encrypted_content="opaque"), call],
            ),
            NS(status="completed", output=[msg]),
        ]
    )
    schema = {"name": "reply", "schema": {"type": "object"}, "strict": True}
    req = replace(
        _make_request(response_schema=schema),
        tools=(
            AIToolSpec(
                name="lookup", description="read", parameters={"type": "object"}
            ),
        ),
        images=(AIImage(data=b"fake", label="map"),),
        max_output_tokens=150,
    )
    dispatch = AsyncMock(return_value="found")
    result = await OpenAIProvider(client=client).execute(
        req,
        model="gpt-6.1-terra",
        dispatch=dispatch,
    )
    assert result == '{"ok":true}'
    dispatch.assert_awaited_once_with("lookup", {"n": 1})
    args = client.responses.create.await_args.kwargs
    assert args["store"] is False
    assert args["text"]["format"]["strict"]
    assert args["input"][1]["content"][1]["type"] == "input_image"
    assert args["input"][-1]["call_id"] == "abc"
    assert args["input"][-3].encrypted_content == "opaque"
    assert args["input"][-2] is call
    assert args["include"] == ["reasoning.encrypted_content"]
    assert args["input"][-1]["type"] == "function_call_output"
    assert args["max_output_tokens"] == 150
    assert args["reasoning"] == {"effort": "low"}


@pytest.mark.parametrize("arguments", ["bad", "{}", '{"n":1}', '{"n":1,"n":2}'])
def test_invalid_or_duplicate_batch_rejected(arguments):
    from types import SimpleNamespace as NS
    from core.runtime.ai.routing import ModelPolicyError
    from core.runtime.ai.providers.openai_provider import _validate_turn

    call = NS(id="same", function=NS(name="read", arguments=arguments))
    tools = [{"function": {"name": "read", "parameters": {"required": ["n"]}}}]
    with pytest.raises(ModelPolicyError):
        _validate_turn(
            NS(), [call, call] if arguments == '{"n":1}' else [call], tools, set()
        )


@pytest.mark.asyncio
async def test_luna_chat_disables_reasoning_and_storage():
    client = MagicMock()
    client.with_options.return_value = client
    response = _response('{"ok":true}')
    response.choices[0].message.refusal = None
    response.choices[0].finish_reason = "stop"
    response.choices[0].message.tool_calls = []
    client.chat.completions.create = AsyncMock(return_value=response)
    await OpenAIProvider(client=client).execute(_make_request(), model="gpt-6-luna")
    sent = client.chat.completions.create.await_args.kwargs
    assert sent["reasoning_effort"] == "none"
    assert sent["store"] is False
    assert sent["max_completion_tokens"] == 1500


@pytest.mark.asyncio
async def test_responses_refusal_and_incomplete_never_dispatch():
    from types import SimpleNamespace as NS
    from core.runtime.ai.routing import ModelPolicyError

    client = MagicMock()
    client.with_options.return_value = client
    msg = NS(type="message", content=[NS(type="refusal")])
    client.responses.create = AsyncMock(
        return_value=NS(status="completed", output=[msg])
    )
    with pytest.raises(ModelPolicyError):
        await OpenAIProvider(client=client).execute(
            _make_request(), model="gpt-6.2-sol"
        )


@pytest.mark.parametrize("model", ["gpt-6.1-terra", "gpt-6.2-sol", "gpt-6.3-astra"])
async def test_responses_sdk_replays_ordered_private_state_and_vision(model, caplog):
    """Serialize each request with the installed SDK against in-memory HTTP."""
    import json
    from dataclasses import replace

    import httpx
    import openai
    from core.runtime.ai.contracts import AIImage, AIToolSpec

    sent = []
    reasoning = {
        "type": "reasoning",
        "id": "rs_test",
        "summary": [],
        "encrypted_content": "private-opaque-state",
    }
    call = {
        "type": "function_call",
        "id": "fc_test",
        "call_id": "call_test",
        "name": "lookup",
        "arguments": "{}",
        "status": "completed",
    }

    def message(phase, content):
        return {
            "id": "msg_" + phase,
            "role": "assistant",
            "type": "message",
            "phase": phase,
            "status": "completed",
            "content": [{"type": "output_text", "text": content, "annotations": []}],
        }

    def answer(request):
        sent.append(json.loads(request.content))
        output = (
            [reasoning, message("commentary", "working"), call]
            if len(sent) == 1
            else [
                message("commentary", "internal"),
                message("final_answer", '{"ok":true}'),
            ]
        )
        return httpx.Response(
            200,
            json={
                "id": f"resp_{len(sent)}",
                "object": "response",
                "model": model,
                "created_at": 1,
                "status": "completed",
                "output": output,
            },
        )

    schema = {
        "name": "reply",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {"ok": {"type": "boolean"}},
            "additionalProperties": False,
            "required": ["ok"],
        },
    }
    original = _make_request(response_schema=schema)
    req = replace(
        original,
        context=replace(original.context, task=AITask.GENERAL_NL_ANSWER),
        images=(AIImage(data=b"fake", label="map"),),
        tools=(
            AIToolSpec(
                name="lookup", description="read", parameters={"type": "object"}
            ),
        ),
    )
    dispatch = AsyncMock(return_value="found")
    async with openai.AsyncOpenAI(
        api_key="offline",
        base_url="https://invalid.invalid/v1",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(answer)),
    ) as sdk:
        result = await OpenAIProvider(client=sdk).execute(
            req, model=model, dispatch=dispatch
        )
    assert result == '{"ok":true}'
    dispatch.assert_awaited_once_with("lookup", {})
    first, second = sent
    assert all(x["store"] is False and "previous_response_id" not in x for x in sent)
    assert first["text"]["format"] == {"type": "json_schema", **schema}
    assert first["input"][1]["content"][1] == {
        "type": "input_image",
        "image_url": "data:image/jpeg;base64,ZmFrZQ==",
        "detail": "high",
    }
    replay = second["input"][2:]
    assert [i["type"] for i in replay] == [
        "reasoning",
        "message",
        "function_call",
        "function_call_output",
    ]
    assert replay[0]["encrypted_content"] == reasoning["encrypted_content"]
    assert replay[1]["phase"] == "commentary"
    assert replay[2]["call_id"] == replay[3]["call_id"] == "call_test"
    assert replay[3]["output"] == "found"
    assert reasoning["encrypted_content"] not in caplog.text


@pytest.mark.parametrize(
    "bad", ["no_continuation", "missing_name", "malformed", "error", "incomplete"]
)
async def test_ambiguous_responses_never_dispatch(bad):
    from dataclasses import replace
    from types import SimpleNamespace as NS
    from core.runtime.ai.contracts import AIToolSpec
    from core.runtime.ai.routing import ModelPolicyError

    call = NS(type="function_call", call_id="abc", name="lookup", arguments="{}")
    raw = NS(status="completed", output=[call])
    if bad == "no_continuation":
        raw.output.insert(0, NS(type="reasoning", encrypted_content=""))
    elif bad == "missing_name":
        del call.name
    elif bad == "malformed":
        raw.output.append(NS(type="message", content=None))
    elif bad == "error":
        raw.error = NS(message="private")
    else:
        call.status = "incomplete"
    req = replace(
        _make_request(), tools=(AIToolSpec("lookup", "read", {"type": "object"}),)
    )
    client = MagicMock()
    client.with_options.return_value = client
    client.responses.create = AsyncMock(return_value=raw)
    dispatch = AsyncMock()
    with pytest.raises(ModelPolicyError):
        await OpenAIProvider(client=client).execute(
            req, model="gpt-6.2-sol", dispatch=dispatch
        )
    dispatch.assert_not_awaited()

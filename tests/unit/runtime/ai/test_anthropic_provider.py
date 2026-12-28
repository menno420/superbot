"""Anthropic (Claude) provider adapter tests.

Mirrors the OpenAI tool-calling tests against the Anthropic Messages-API
shape, and pins the provider-neutral wiring:

* The adapter runs a bounded tool_use/tool_result loop and returns text.
* ``dispatch=None`` → no tools offered (single-shot), identical behaviour.
* The loop is bounded by ``_TOOL_HOP_LIMIT``.
* ``max_tokens`` is always sent (Anthropic requires it).
* The system prompt is sent as a cache-marked block (prompt caching).
* JSON mode unwraps the schema into ``output_config.format``.
* The gateway registers ``anthropic`` and routes tasks to Claude models
  (Sonnet for reasoning, Haiku for light explains).
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core.runtime.ai.contracts import (
    AIImage,
    AIRequest,
    AIRequestContext,
    AIResponseMode,
    AIScope,
    AITask,
    AIToolChoice,
    AIToolSpec,
    ToolRequirementMode,
)
from core.runtime.ai.gateway import AIGateway
from core.runtime.ai.providers.anthropic_provider import (
    _TOOL_HOP_LIMIT,
    AnthropicProvider,
)
from core.runtime.ai.routing import (
    ModelPolicyError,
    clear_overrides,
    default_model_for,
    resolve,
)

# --- fakes -------------------------------------------------------------


def _text_block(text):
    return SimpleNamespace(type="text", text=text)


def _tool_use_block(block_id, name, tool_input):
    return SimpleNamespace(type="tool_use", id=block_id, name=name, input=tool_input)


def _response(blocks, *, stop_reason="end_turn"):
    return SimpleNamespace(
        content=blocks, stop_reason=stop_reason, model="claude-haiku-5-5"
    )


class _FakeMessages:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls: list[dict] = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        return self._responses.pop(0)


class _FakeAnthropic:
    def __init__(self, responses):
        self.messages = _FakeMessages(responses)


def _request(*names: str, mode=AIResponseMode.TEXT, response_schema=None) -> AIRequest:
    specs = tuple(
        AIToolSpec(
            name=name,
            description=f"{name} description",
            parameters={"type": "object", "properties": {}},
        )
        for name in names
    )
    return AIRequest(
        context=AIRequestContext(
            task=AITask.GENERAL_NL_ANSWER,
            scope=AIScope.USER,
            source="test",
        ),
        system_prompt="system",
        payload={"text": "hi"},
        mode=mode,
        response_schema=response_schema,
        timeout_seconds=5.0,
        tools=specs,
    )


# --- provider-level loop ----------------------------------------------


async def test_provider_runs_tool_loop_and_returns_final_text():
    client = _FakeAnthropic(
        [
            _response(
                [_tool_use_block("tu1", "get_server_time", {})],
                stop_reason="tool_use",
            ),
            _response([_text_block("It is noon.")]),
        ],
    )
    provider = AnthropicProvider(client=client)
    calls: list[tuple[str, dict]] = []

    async def dispatch(name, args):
        calls.append((name, args))
        return '{"utc": "2026-05-29T12:00:00+00:00"}'

    text = await provider.execute(
        _request("get_server_time"),
        model="claude-haiku-4-5",
        dispatch=dispatch,
    )

    assert text == "It is noon."
    assert calls == [("get_server_time", {})]
    first = client.messages.calls[0]
    # Anthropic tool shape: flat name/description/input_schema (no "function").
    assert first["tools"][0]["input_schema"] == {"type": "object", "properties": {}}
    assert "max_tokens" in first  # required by the Messages API
    # The follow-up call carried the tool_result back as a user turn.
    second = client.messages.calls[1]["messages"]
    assert any(
        isinstance(m["content"], list)
        and any(
            isinstance(b, dict) and b.get("tool_use_id") == "tu1" for b in m["content"]
        )
        for m in second
        if isinstance(m.get("content"), list)
    )


async def test_provider_without_dispatch_never_offers_tools():
    client = _FakeAnthropic([_response([_text_block("plain answer")])])
    provider = AnthropicProvider(client=client)

    text = await provider.execute(
        _request("get_server_time"),
        model="claude-sonnet-4-6",
        dispatch=None,
    )

    assert text == "plain answer"
    assert len(client.messages.calls) == 1
    assert "tools" not in client.messages.calls[0]


async def test_provider_tool_loop_is_bounded():
    responses = [
        _response([_tool_use_block(f"tu{i}", "t", {})], stop_reason="tool_use")
        for i in range(_TOOL_HOP_LIMIT)
    ]
    responses.append(_response([_text_block("forced final")]))
    client = _FakeAnthropic(responses)
    provider = AnthropicProvider(client=client)

    hops = 0

    async def dispatch(name, args):
        nonlocal hops
        hops += 1
        return "{}"

    text = await provider.execute(
        _request("t"),
        model="claude-sonnet-4-6",
        dispatch=dispatch,
    )

    assert text == "forced final"
    assert hops == _TOOL_HOP_LIMIT
    assert "tools" not in client.messages.calls[-1]


async def test_system_prompt_is_sent_as_cache_marked_block():
    client = _FakeAnthropic([_response([_text_block("ok")])])
    provider = AnthropicProvider(client=client)

    await provider.execute(_request(), model="claude-sonnet-4-6")

    system = client.messages.calls[0]["system"]
    assert isinstance(system, list)
    assert system[0]["cache_control"] == {"type": "ephemeral"}
    assert system[0]["text"] == "system"


async def test_max_tokens_is_forwarded_from_request():
    client = _FakeAnthropic([_response([_text_block("ok")])])
    provider = AnthropicProvider(client=client)
    request = AIRequest(
        context=AIRequestContext(
            task=AITask.GENERAL_NL_ANSWER,
            scope=AIScope.USER,
            source="test",
        ),
        system_prompt="system",
        payload={"text": "hi"},
        mode=AIResponseMode.TEXT,
        max_output_tokens=1234,
    )

    await provider.execute(request, model="claude-sonnet-4-6")

    assert client.messages.calls[0]["max_tokens"] == 1234


async def test_json_mode_unwraps_schema_into_output_config():
    inner = {
        "type": "object",
        "properties": {"ok": {"type": "boolean"}},
        "additionalProperties": False,
    }
    client = _FakeAnthropic([_response([_text_block('{"ok": true}')])])
    provider = AnthropicProvider(client=client)

    request = _request(
        mode=AIResponseMode.JSON,
        # The neutral contract carries the OpenAI json_schema wrapper.
        response_schema={"name": "r", "schema": inner, "strict": True},
    )
    text = await provider.execute(request, model="claude-sonnet-4-6")

    assert text == '{"ok": true}'
    output_config = client.messages.calls[0]["output_config"]
    assert output_config["format"]["type"] == "json_schema"
    assert output_config["format"]["schema"] == inner  # wrapper unwrapped


# --- gateway registration + routing -----------------------------------


def test_gateway_registers_anthropic_by_default():
    gateway = AIGateway()
    provider = gateway.get_provider("anthropic")
    assert provider is not None
    assert provider.name == "anthropic"


def test_routing_picks_claude_models_for_anthropic(monkeypatch):
    clear_overrides()
    monkeypatch.setenv("AI_DEFAULT_PROVIDER", "anthropic")

    nl = resolve(AITask.GENERAL_NL_ANSWER)
    assert nl.provider == "anthropic"
    assert nl.model == "claude-haiku-5-5"  # live chat → fast tier

    proposed = resolve(AITask.SETTINGS_PROPOSE)
    assert proposed.model == "claude-sonnet-4-6"  # non-real-time → reasoning tier

    helped = resolve(AITask.HELP_ANSWER)
    assert helped.model == "claude-haiku-5-5"  # light tier

    # The helper is also usable directly.
    assert (
        default_model_for("anthropic", AITask.SETTINGS_PROPOSE) == "claude-sonnet-4-6"
    )
    monkeypatch.delenv("AI_OPENAI_MINI_SUCCESSOR", raising=False)
    assert default_model_for("openai", AITask.HELP_ANSWER) == "gpt-4o-mini"
    monkeypatch.setenv("AI_OPENAI_MINI_SUCCESSOR", "gpt-6-luna")
    assert default_model_for("openai", AITask.HELP_ANSWER) == "gpt-6-luna"


async def test_gateway_end_to_end_tool_loop_via_anthropic(monkeypatch):
    monkeypatch.setenv("AI_ENABLED", "1")
    monkeypatch.setenv("AI_TOOLS_ENABLED", "1")
    monkeypatch.setenv("AI_DEFAULT_PROVIDER", "anthropic")
    clear_overrides()
    client = _FakeAnthropic(
        [
            _response(
                [_tool_use_block("tu1", "get_server_time", {})],
                stop_reason="tool_use",
            ),
            _response([_text_block("Done at noon.")]),
        ],
    )
    gateway = AIGateway(providers={"anthropic": AnthropicProvider(client=client)})
    seen: dict = {}

    async def time_handler(_args):
        seen["called"] = True
        return {"utc": "2026-05-29T12:00:00+00:00"}

    response = await gateway.execute(
        _request("get_server_time"),
        tool_handlers={"get_server_time": time_handler},
    )

    assert response.degraded is False
    assert response.provider == "anthropic"
    assert response.model == "claude-haiku-5-5"  # GENERAL_NL_ANSWER → fast tier
    assert response.text == "Done at noon."
    assert seen.get("called") is True


async def test_haiku_named_tool_image_then_answer():
    client = _FakeAnthropic(
        [
            _response([_tool_use_block("a", "lookup", {})], stop_reason="tool_use"),
            _response([_text_block("Grounded")]),
        ]
    )
    handler = AsyncMock(return_value="{}")
    request = replace(
        _request("lookup"),
        images=(AIImage(b"synthetic", "example"),),
        max_output_tokens=356,
        tool_choice=AIToolChoice(ToolRequirementMode.REQUIRED_TOOL, "lookup"),
    )
    result = await AnthropicProvider(client=client).execute(
        request, model="claude-haiku-5-5", dispatch=handler
    )
    assert result == "Grounded"
    handler.assert_awaited_once_with("lookup", {})
    first, second = client.messages.calls
    assert first["tool_choice"] == {"type": "tool", "name": "lookup"}
    assert second["tool_choice"] == {"type": "auto"}
    assert first["messages"][0]["content"][1]["type"] == "image"
    for call in (first, second):
        assert call["thinking"] == {"type": "disabled"}
        assert call["max_tokens"] == 356
        assert call["system"][0]["cache_control"] == {"type": "ephemeral"}
        assert set(call).isdisjoint({"temperature", "top_p", "top_k", "stream"})


@pytest.mark.parametrize(
    ("model", "stop"),
    [
        ("claude-haiku-5-5", "refusal"),
        ("claude-haiku-5-5", "max_tokens"),
        ("claude-haiku-5-5", "model_context_window_exceeded"),
        (None, "end_turn"),
        ("claude-haiku-4-5", "end_turn"),
        ("claude-haiku-5-5", None),
    ],
)
async def test_no_vendor_retry_or_partial_text(monkeypatch, model, stop):
    monkeypatch.setenv("AI_ENABLED", "1")
    monkeypatch.setenv("AI_DEFAULT_PROVIDER", "anthropic")
    monkeypatch.setenv("AI_FALLBACK_PROVIDER", "openai")
    reply = _response([_text_block("partial")], stop_reason=stop)
    reply.model = model
    client = _FakeAnthropic([reply])
    other = SimpleNamespace(name="openai", execute=AsyncMock(return_value="unexpected"))
    gateway = AIGateway(
        providers={"anthropic": AnthropicProvider(client=client), "openai": other}
    )
    result = await gateway.execute(_request())
    assert (
        result.degraded and result.fallback_reason == "model_policy" and not result.text
    )
    other.execute.assert_not_awaited()


async def test_haiku_structured_and_rollback():
    schema = {"type": "object", "properties": {}, "additionalProperties": False}
    for model in ("claude-haiku-5-5", "claude-haiku-4-5-20251001"):
        response = _response([_text_block("{}")])
        response.model = model
        client = _FakeAnthropic([response])
        await AnthropicProvider(client=client).execute(
            _request(
                mode=AIResponseMode.JSON,
                response_schema={"name": "sample", "schema": schema},
            ),
            model=model,
        )
        call = client.messages.calls[0]
        assert call["output_config"]["format"]["schema"] == schema
        assert ("thinking" in call) == (model == "claude-haiku-5-5")


def test_baseline_keeps_dedicated_routes():
    assert default_model_for("anthropic", AITask.PROJMOON_ANSWER) == "claude-haiku-5-5"
    for task in (
        AITask.PORTRAIT_CHECK,
        AITask.IMAGE_FIGHT_CHECK,
        AITask.ADVENTURE_TELL,
        AITask.VIDEO_QA,
    ):
        assert default_model_for("anthropic", task) == "claude-haiku-4-5"


async def test_haiku_ambiguous_failure_never_replayed(monkeypatch, caplog):
    monkeypatch.setenv("AI_ENABLED", "1")
    monkeypatch.setenv("AI_DEFAULT_PROVIDER", "anthropic")
    monkeypatch.setenv("AI_FALLBACK_PROVIDER", "openai")
    client = _FakeAnthropic([])
    fault = RuntimeError("sentinel_private_body")
    fault.status_code = 503
    client.messages.create = AsyncMock(side_effect=fault)
    other = SimpleNamespace(name="openai", execute=AsyncMock(return_value="unexpected"))
    gateway = AIGateway(
        providers={"anthropic": AnthropicProvider(client=client), "openai": other}
    )
    result = await gateway.execute(_request())
    assert result.degraded and result.fallback_reason == "model_policy"
    assert "sentinel_private_body" not in caplog.text
    client.messages.create.assert_awaited_once()
    other.execute.assert_not_awaited()


@pytest.mark.parametrize(
    ("status", "code", "image_rejection"),
    [
        (413, None, True),
        (415, None, True),
        (400, "image_input_not_supported", True),
        (422, "unsupported_image", True),
        (400, None, False),
        (403, "unsupported_image", False),
        (429, None, False),
        (503, None, False),
    ],
)
async def test_image_guard_preserves_only_definite_first_hop_rejections(
    status,
    code,
    image_rejection,
):
    client = _FakeAnthropic([])
    fault = RuntimeError("private")
    fault.status_code = status
    fault.code = code
    client.messages.create = AsyncMock(side_effect=fault)
    req = replace(_request(), images=(AIImage(b"synthetic", "example"),))
    with pytest.raises(RuntimeError) as error:
        await AnthropicProvider(client=client).execute(req, model="claude-haiku-5-5")
    if image_rejection:
        assert error.value is fault
    else:
        assert isinstance(error.value, ModelPolicyError)
    client.messages.create.assert_awaited_once()


async def test_haiku_preserves_cancellation():
    client = _FakeAnthropic([])
    client.messages.create = AsyncMock(side_effect=asyncio.CancelledError)
    with pytest.raises(asyncio.CancelledError):
        await AnthropicProvider(client=client).execute(
            _request(), model="claude-haiku-5-5"
        )
    client.messages.create.assert_awaited_once()


async def test_image_rejection_after_dispatch_never_replays_tool():
    client = _FakeAnthropic([])
    fault = RuntimeError("private")
    fault.status_code = 413
    client.messages.create = AsyncMock(
        side_effect=[
            _response([_tool_use_block("a", "lookup", {})], stop_reason="tool_use"),
            fault,
        ]
    )
    req = replace(_request("lookup"), images=(AIImage(b"synthetic", "example"),))
    handler = AsyncMock(return_value="{}")
    with pytest.raises(ModelPolicyError):
        await AnthropicProvider(client=client).execute(
            req,
            model="claude-haiku-5-5",
            dispatch=handler,
        )
    handler.assert_awaited_once_with("lookup", {})
    assert client.messages.create.await_count == 2

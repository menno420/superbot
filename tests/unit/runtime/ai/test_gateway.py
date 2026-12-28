"""AIGateway pipeline tests — Module 1 of the AI/BTD6 plan.

The gateway is the single chokepoint for AI provider calls. These
tests pin the behaviour the plan requires:

* Typed :class:`AIResponse` returned for every code path.
* Degrades on provider exception (never re-raises).
* Degrades on timeout.
* Degrades when feature-flag is off.
* Redaction is invoked before the provider sees the payload.
* JSON-mode parses successfully into ``response.data``.
* JSON-mode flags ``degraded`` on bad JSON without raising.
* Safety prechecks short-circuit oversized payloads.
"""

from __future__ import annotations

import asyncio

import pytest

from core.runtime.ai.contracts import (
    AIRequest,
    AIRequestContext,
    AIResponseMode,
    AIScope,
    AITask,
)
from core.runtime.ai.diagnostics import DiagnosticsCollector
from core.runtime.ai.gateway import AIGateway
from core.runtime.ai.providers.base import ProviderUnavailableError

_DEFAULT_PAYLOAD = {"hello": "world"}


def _make_request(
    *,
    mode: AIResponseMode = AIResponseMode.JSON,
    payload: dict | None = None,
    system_prompt: str = "Test system prompt.",
    timeout: float = 5.0,
) -> AIRequest:
    return AIRequest(
        context=AIRequestContext(
            task=AITask.HELP_ANSWER,
            scope=AIScope.USER,
            source="test",
        ),
        system_prompt=system_prompt,
        payload=_DEFAULT_PAYLOAD if payload is None else payload,
        mode=mode,
        timeout_seconds=timeout,
    )


class _FakeProvider:
    """Provider that returns a configurable text or raises."""

    name = "fake"

    def __init__(
        self, *, text: str | None = None, exc: Exception | None = None
    ) -> None:
        self._text = text
        self._exc = exc
        self.received_request: AIRequest | None = None
        self.received_model: str | None = None

    async def execute(self, request: AIRequest, *, model: str) -> str:
        self.received_request = request
        self.received_model = model
        if self._exc is not None:
            raise self._exc
        if self._text is None:
            raise RuntimeError("FakeProvider configured with neither text nor exc")
        return self._text


@pytest.fixture(autouse=True)
def _enable_ai(monkeypatch):
    """Module 1 ships AI disabled by default; enable for these tests."""
    monkeypatch.setenv("AI_ENABLED", "1")
    yield


def _gateway_with(provider: _FakeProvider) -> tuple[AIGateway, DiagnosticsCollector]:
    collector = DiagnosticsCollector()
    gateway = AIGateway(providers={"fake": provider}, collector=collector)
    return gateway, collector


@pytest.mark.asyncio
async def test_gateway_returns_typed_ai_response():
    provider = _FakeProvider(text='{"answer": 42}')
    gateway, _ = _gateway_with(provider)

    request = _make_request()
    response = await gateway.execute(request, provider_override=provider)

    assert response.task is AITask.HELP_ANSWER
    assert response.provider == "fake"
    assert response.degraded is False
    assert response.data == {"answer": 42}
    assert response.text == '{"answer": 42}'


@pytest.mark.asyncio
async def test_gateway_degrades_on_provider_exception(caplog):
    provider = _FakeProvider(exc=RuntimeError("upstream rate limit"))
    gateway, collector = _gateway_with(provider)

    response = await gateway.execute(
        _make_request(),
        provider_override=provider,
    )

    assert response.degraded is True
    assert response.fallback_reason == "provider_error:RuntimeError"
    assert "upstream rate limit" not in caplog.text
    snap = collector.snapshot()
    assert snap.failures_observed == 1
    assert snap.degraded is True


@pytest.mark.asyncio
async def test_gateway_degrades_on_timeout():
    class _SlowProvider:
        name = "fake"

        async def execute(self, request: AIRequest, *, model: str) -> str:
            await asyncio.sleep(10)  # well past the 0.05s timeout below
            return "never"

    provider = _SlowProvider()
    gateway = AIGateway(providers={"fake": provider}, collector=DiagnosticsCollector())

    request = _make_request(timeout=0.05)
    response = await gateway.execute(request, provider_override=provider)

    assert response.degraded is True
    assert response.fallback_reason is not None
    assert "timeout" in response.fallback_reason


@pytest.mark.asyncio
async def test_gateway_degrades_on_provider_unavailable():
    provider = _FakeProvider(exc=ProviderUnavailableError("OPENAI_API_KEY missing"))
    gateway, _ = _gateway_with(provider)

    response = await gateway.execute(_make_request(), provider_override=provider)

    assert response.degraded is True
    assert response.fallback_reason == "provider_unavailable"


@pytest.mark.asyncio
async def test_gateway_redacts_payload_before_provider_call():
    """The provider must never see un-redacted strings."""
    provider = _FakeProvider(text='{"ok": true}')
    gateway, _ = _gateway_with(provider)

    sensitive_payload = {
        "user_email": "alice@example.com",
        "api_key": "sk-1234567890abcdefghi",
        "nested": {"db_url": "postgres://user:secret@host/db"},
    }
    request = _make_request(payload=sensitive_payload)
    await gateway.execute(request, provider_override=provider)

    assert provider.received_request is not None
    received = provider.received_request.payload
    assert "alice@example.com" not in str(received)
    assert "sk-1234567890" not in str(received)
    assert "postgres://" not in str(received)


@pytest.mark.asyncio
async def test_gateway_json_mode_parses_data():
    provider = _FakeProvider(text='{"recommendations": [{"id": 1}]}')
    gateway, _ = _gateway_with(provider)

    response = await gateway.execute(
        _make_request(mode=AIResponseMode.JSON),
        provider_override=provider,
    )

    assert response.degraded is False
    assert response.data == {"recommendations": [{"id": 1}]}


@pytest.mark.asyncio
async def test_gateway_json_mode_marks_degraded_on_bad_json():
    provider = _FakeProvider(text="not actually json {{")
    gateway, collector = _gateway_with(provider)

    response = await gateway.execute(
        _make_request(mode=AIResponseMode.JSON),
        provider_override=provider,
    )

    assert response.degraded is True
    assert response.fallback_reason is not None
    assert "invalid_json" in response.fallback_reason
    snap = collector.snapshot()
    assert snap.failures_observed == 1


@pytest.mark.asyncio
async def test_gateway_text_mode_returns_raw_text():
    provider = _FakeProvider(text="plain prose answer")
    gateway, _ = _gateway_with(provider)

    response = await gateway.execute(
        _make_request(mode=AIResponseMode.TEXT),
        provider_override=provider,
    )

    assert response.degraded is False
    assert response.text == "plain prose answer"
    assert response.data is None


@pytest.mark.asyncio
async def test_gateway_short_circuits_oversized_payload():
    provider = _FakeProvider(text='{"ok": true}')
    gateway, _ = _gateway_with(provider)

    big = {"data": "x" * (300 * 1024)}  # 300 KiB — over the 256 KiB cap
    request = _make_request(payload=big)
    response = await gateway.execute(request, provider_override=provider)

    assert response.degraded is True
    assert "safety" in (response.fallback_reason or "")
    assert provider.received_request is None  # provider never invoked


@pytest.mark.asyncio
async def test_gateway_short_circuits_empty_payload():
    provider = _FakeProvider(text='{"ok": true}')
    gateway, _ = _gateway_with(provider)

    request = _make_request(payload={})
    response = await gateway.execute(request, provider_override=provider)

    assert response.degraded is True
    assert "empty payload" in (response.fallback_reason or "")
    assert provider.received_request is None


@pytest.mark.asyncio
async def test_gateway_respects_feature_flag(monkeypatch):
    monkeypatch.setenv("AI_ENABLED", "0")
    provider = _FakeProvider(text='{"ok": true}')
    gateway = AIGateway(providers={"fake": provider}, collector=DiagnosticsCollector())

    # No override: routing resolves to default provider, but the feature
    # flag check should fire first and degrade without calling anyone.
    request = _make_request()
    response = await gateway.execute(request)

    assert response.degraded is True
    assert "feature_flag" in (response.fallback_reason or "")
    assert provider.received_request is None


@pytest.mark.asyncio
async def test_gateway_provider_override_bypasses_feature_flag():
    """provider_override is the test/test-injection seam; flag does not apply."""
    provider = _FakeProvider(text='{"ok": true}')
    gateway, _ = _gateway_with(provider)

    response = await gateway.execute(_make_request(), provider_override=provider)
    assert response.degraded is False
    assert provider.received_request is not None


# ---------------------------------------------------------------------------
# Provider-fault fallback cascade (AI_FALLBACK_PROVIDER)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fallback_used_when_primary_degrades(monkeypatch):
    """A transport fault on the primary retries the configured fallback."""
    monkeypatch.setenv("AI_FALLBACK_PROVIDER", "backup")
    primary = _FakeProvider(exc=ProviderUnavailableError("primary down"))
    primary.name = "deterministic"
    backup = _FakeProvider(text="recovered answer")
    backup.name = "backup"
    gateway = AIGateway(
        providers={"deterministic": primary, "backup": backup},
        collector=DiagnosticsCollector(),
    )
    # Route resolves to "deterministic" by default; no provider_override so
    # the fallback path is eligible.
    response = await gateway.execute(
        _make_request(mode=AIResponseMode.TEXT),
    )
    assert response.degraded is False
    assert response.provider == "backup"
    assert response.text == "recovered answer"
    assert backup.received_request is not None


@pytest.mark.asyncio
async def test_no_fallback_without_env(monkeypatch):
    """With no AI_FALLBACK_PROVIDER the degraded primary response stands."""
    monkeypatch.delenv("AI_FALLBACK_PROVIDER", raising=False)
    primary = _FakeProvider(exc=ProviderUnavailableError("primary down"))
    gateway = AIGateway(
        providers={"deterministic": primary},
        collector=DiagnosticsCollector(),
    )
    response = await gateway.execute(_make_request(mode=AIResponseMode.TEXT))
    assert response.degraded is True
    assert response.fallback_reason == "provider_unavailable"


@pytest.mark.asyncio
async def test_provider_override_disables_fallback(monkeypatch):
    """The test/injection seam (provider_override) never triggers fallback."""
    monkeypatch.setenv("AI_FALLBACK_PROVIDER", "backup")
    primary = _FakeProvider(exc=RuntimeError("boom"))
    backup = _FakeProvider(text="should not be used")
    gateway = AIGateway(
        providers={"backup": backup},
        collector=DiagnosticsCollector(),
    )
    response = await gateway.execute(
        _make_request(mode=AIResponseMode.TEXT),
        provider_override=primary,
    )
    assert response.degraded is True
    assert backup.received_request is None


@pytest.mark.asyncio
async def test_bad_json_does_not_trigger_fallback(monkeypatch):
    """A bad-JSON degrade is a model-output issue, not an outage."""
    monkeypatch.setenv("AI_FALLBACK_PROVIDER", "backup")
    primary = _FakeProvider(text="not json {{")
    backup = _FakeProvider(text='{"ok": true}')
    gateway = AIGateway(
        providers={"deterministic": primary, "backup": backup},
        collector=DiagnosticsCollector(),
    )
    response = await gateway.execute(_make_request(mode=AIResponseMode.JSON))
    assert response.degraded is True
    assert "invalid_json" in (response.fallback_reason or "")
    assert backup.received_request is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "detail, reason",
    [
        ("blocked", "model_policy"),
        ("funding_unavailable", "funding_unavailable"),
        ("funding_unresolved", "funding_unresolved"),
    ],
)
async def test_fallback_refusal_is_terminal(monkeypatch, detail, reason):
    from core.runtime.ai.routing import ModelPolicyError

    monkeypatch.setenv("AI_FALLBACK_PROVIDER", "backup")
    primary = _FakeProvider(exc=ProviderUnavailableError("primary down"))
    primary.name = "deterministic"
    backup = _FakeProvider(exc=ModelPolicyError(detail))
    backup.name = "backup"
    gateway = AIGateway(
        providers={"deterministic": primary, "backup": backup},
        collector=DiagnosticsCollector(),
    )
    response = await gateway.execute(_make_request(mode=AIResponseMode.TEXT))
    assert response.degraded
    assert response.provider == "backup"
    assert response.fallback_reason == reason


@pytest.mark.parametrize(
    "case",
    [
        "timeout",
        "error",
        "tools",
        "image",
        "admin",
        "model",
        "task",
        "guild",
        "funding",
        "retired",
    ],
)
async def test_no_replay_after_uncertain_or_sensitive_attempt(monkeypatch, case):
    from dataclasses import replace
    from unittest.mock import AsyncMock
    from utils.db import ai as ai_db

    monkeypatch.setenv("AI_FALLBACK_PROVIDER", "backup")
    failure = {
        "timeout": asyncio.TimeoutError(),
        "error": RuntimeError("private"),
        "retired": ProviderUnavailableError("model_retired"),
    }.get(case, ProviderUnavailableError("private"))
    primary = _FakeProvider(exc=failure)
    primary.name = "deterministic"
    backup = _FakeProvider(text="unexpected")
    bot = AIGateway(providers={"deterministic": primary, "backup": backup})
    req = _make_request(mode=AIResponseMode.TEXT)
    if case == "tools":
        req = replace(req, tools=(object(),))
    if case == "image":
        req = replace(req, images=(object(),))
    if case == "admin":
        req = replace(req, context=replace(req.context, scope=AIScope.ADMIN))
    if case == "task":
        monkeypatch.setenv("AI_ROUTING_HELP_ANSWER", "deterministic:fixed")
    if case == "guild":
        req = replace(req, context=replace(req.context, guild_id=42))
        monkeypatch.setattr(
            ai_db,
            "get_guild_policy",
            AsyncMock(
                return_value={"enabled": True, "default_provider": "deterministic"}
            ),
        )
    if case == "funding":
        monkeypatch.setenv("AI_OPENAI_FUNDING_PERIOD", "")
    response = await bot.execute(
        req, model_override="fixed" if case == "model" else None
    )
    assert primary.received_request is not None
    assert response.degraded and "private" not in repr(response)
    assert backup.received_request is None


async def test_tool_error_diagnostics_never_include_arguments(caplog):
    from dataclasses import replace
    from core.runtime.ai.contracts import AIToolSpec

    async def broken(args):
        raise ValueError(args["private"])

    bot = AIGateway()
    req = replace(_make_request(), tools=(AIToolSpec("lookup", "fixture", {}),))
    dispatch = bot._build_dispatch(req, {"lookup": broken}, "fake")
    with caplog.at_level("WARNING", logger="bot.runtime.ai.gateway"):
        result = await dispatch("lookup", {"private": "sensitive-sentinel"})
    assert "tool_failed" in result
    assert "ValueError" in caplog.text
    assert "sensitive-sentinel" not in result + caplog.text


async def test_member_history_never_falls_back_to_another_vendor(monkeypatch):
    from dataclasses import replace
    from unittest.mock import AsyncMock
    from utils.db import ai as ai_db

    monkeypatch.setattr(
        ai_db, "get_guild_policy", AsyncMock(return_value={"enabled": True})
    )
    monkeypatch.setenv("AI_FALLBACK_PROVIDER", "backup")
    primary = _FakeProvider(exc=ProviderUnavailableError("primary unavailable"))
    primary.name = "deterministic"
    backup = _FakeProvider(text="unexpected")
    bot = AIGateway(providers={"deterministic": primary, "backup": backup})
    req = _make_request(mode=AIResponseMode.TEXT, payload={"text": "synthetic history"})
    for guild in (None, 42):
        scoped = replace(req, context=replace(req.context, guild_id=guild, actor_id=7))
        response = await bot.execute(scoped)
        assert response.degraded and response.fallback_reason == "provider_unavailable"
    assert backup.received_request is None

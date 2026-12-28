"""Images require current server consent. Provider errors can contain the image."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core.runtime.ai import gateway
from core.runtime.ai.contracts import (
    AIImage,
    AIRequest,
    AIRequestContext,
    AIScope,
    AITask,
)
from core.runtime.ai.diagnostics import DiagnosticsCollector
from core.runtime.ai.providers.base import ProviderUnavailableError

# ruff: noqa: S101

_PRIVATE = "data:image/jpeg;base64,private-pixels"


def _request(guild_id: int | None = 42) -> AIRequest:
    return AIRequest(
        context=AIRequestContext(
            task=AITask.GENERAL_NL_ANSWER, scope=AIScope.USER, guild_id=guild_id
        ),
        system_prompt="Describe.",
        payload={"text": "what is this?"},
        images=(AIImage(b"pixels", "Picture 1"),),
    )


@pytest.fixture
def routed(monkeypatch):
    monkeypatch.setenv("AI_ENABLED", "1")
    monkeypatch.setenv("AI_ROUTING_GENERAL_NL_ANSWER", "openai:gpt-6-luna")
    monkeypatch.setenv("AI_FALLBACK_PROVIDER", "anthropic")
    policy = AsyncMock(return_value={"enabled": True, "see_images": True})
    monkeypatch.setattr(gateway.ai_db, "get_guild_policy", policy)
    primary = SimpleNamespace(name="openai", execute=AsyncMock(return_value="one"))
    secondary = SimpleNamespace(name="anthropic", execute=AsyncMock(return_value="two"))
    collector = DiagnosticsCollector()
    gw = gateway.AIGateway(
        providers={"openai": primary, "anthropic": secondary}, collector=collector
    )
    return gw, primary, secondary, policy, collector


@pytest.mark.parametrize("value", [False, None, "true"])
async def test_no_send_without_current_opt_in(routed, value):
    gw, primary, secondary, policy, collector = routed
    policy.return_value = {"enabled": True, "see_images": value}
    response = await gw.execute(_request())
    assert response.degraded
    assert response.fallback_reason == "vision:disabled"
    primary.execute.assert_not_awaited()
    secondary.execute.assert_not_awaited()
    assert collector.snapshot().requests_observed == 0


@pytest.mark.parametrize("failure", [False, True])
async def test_recheck_before_dispatch_stops_revoked_visual_consent(routed, failure):
    gw, primary, secondary, policy, collector = routed
    allowed = {"enabled": True, "see_images": True}
    revoked = {"enabled": True, "see_images": False}
    policy.side_effect = [
        allowed,
        allowed,
        RuntimeError(_PRIVATE) if failure else revoked,
    ]
    result = await gw.execute(_request())
    expected = "vision:policy_unavailable" if failure else "vision:disabled"
    assert result.fallback_reason == expected
    primary.execute.assert_not_awaited()
    secondary.execute.assert_not_awaited()
    assert collector.snapshot().requests_observed == 0


@pytest.mark.parametrize("rejected", [False, True])
async def test_image_failure_never_shares_pixels_with_another_vendor(routed, rejected):
    gw, primary, secondary, _, collector = routed
    error = RuntimeError(_PRIVATE)
    if rejected:
        error.status_code = 413
    primary.execute.side_effect = error
    response = await gw.execute(_request())
    assert response.fallback_reason == (
        "vision:provider_rejected" if rejected else "vision:provider_error"
    )
    primary.execute.assert_awaited_once()
    secondary.execute.assert_not_awaited()
    assert collector.snapshot().requests_observed == 1


async def test_timeout_cannot_trigger_another_request(routed):
    gw, primary, secondary, _, collector = routed
    primary.execute.side_effect = asyncio.TimeoutError()
    response = await gw.execute(_request())
    assert response.fallback_reason.startswith("timeout:")
    secondary.execute.assert_not_awaited()
    assert collector.snapshot().requests_observed == 1


@pytest.mark.parametrize(
    ("status", "code", "reason"),
    [
        (400, "image_input_not_supported", "provider_incompatible"),
        (400, "invalid_image", "provider_rejected"),
        (413, None, "provider_rejected"),
        (422, None, "provider_error"),
        (422, "invalid_image", "provider_rejected"),
        (422, "unsupported_image", "provider_incompatible"),
        (502, "invalid_image", "provider_error"),
        (401, None, "provider_unavailable"),
        (403, None, "provider_unavailable"),
        (429, None, "provider_unavailable"),
        (502, None, "provider_error"),
        (None, None, "provider_unavailable"),
    ],
)
async def test_diagnostics_never_receive_visual_payloads(
    routed, caplog, status, code, reason
):
    gw, primary, _, policy, collector = routed
    error = RuntimeError(_PRIVATE) if status else ProviderUnavailableError(_PRIVATE)
    error.status_code = status
    error.code = code
    primary.execute.side_effect = error
    result = await gw.execute(_request(None), provider_override=primary)
    policy.assert_not_awaited()
    assert result.fallback_reason == f"vision:{reason}"
    assert collector.snapshot().last_fallback_reason == result.fallback_reason
    assert _PRIVATE not in caplog.text

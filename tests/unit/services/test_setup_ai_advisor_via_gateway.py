"""Module-1 invariant: the setup advisor consumes the AI gateway.

Two checks:

* AST scan — ``setup_ai_advisor`` must not import the ``openai`` SDK
  directly anymore. The provider chokepoint owns that import.
* Behavioural — when ``OpenAISetupAdvisor.ask`` runs, the
  gateway's ``execute`` path is invoked (proven by an injected
  duck-typed client appearing as the provider override).
"""

from __future__ import annotations

import ast
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from services.guild_snapshot import ChannelMeta, GuildSnapshot
from services.setup_advisor_payload import approve, build
from services.setup_ai_advisor import OpenAISetupAdvisor


@pytest.fixture(autouse=True)
def enabled_setup(monkeypatch):
    from utils.db import ai as ai_db

    monkeypatch.setenv("AI_ENABLED", "1")
    monkeypatch.setenv("AI_ROUTING_SETUP_SUGGEST", "openai:gpt-test")
    monkeypatch.setattr(
        ai_db, "get_guild_policy", AsyncMock(return_value={"enabled": True})
    )


def _approval():
    channel = ChannelMeta(
        10, "welcome", "text", None, None, 1, True, True, True, public=True
    )
    snap = GuildSnapshot(guild_id=1, guild_name="X", owner_id=9, channels=(channel,))
    return approve(build(snap, (10,), actor_id=9), snap, 9, recheck=lambda: True)


def test_setup_ai_advisor_does_not_import_openai_sdk():
    """Module 1 moves the OpenAI SDK import into the provider package."""
    path = (
        Path(__file__).resolve().parents[3]
        / "disbot"
        / "services"
        / "setup_ai_advisor.py"
    )
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "openai":
            pytest.fail(
                f"services/setup_ai_advisor.py imports openai at line "
                f"{node.lineno}; it must consume the gateway instead.",
            )
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "openai":
                    pytest.fail(
                        f"services/setup_ai_advisor.py imports openai at line "
                        f"{node.lineno}; it must consume the gateway instead.",
                    )


@pytest.mark.asyncio
async def test_setup_advisor_routes_through_gateway():
    """The injected client must end up driving the OpenAIProvider call."""
    fake_client = MagicMock()
    fake_client.with_options.return_value = fake_client
    fake_client.chat = MagicMock()
    fake_client.chat.completions = MagicMock()
    fake_response = MagicMock()
    fake_message = MagicMock()
    fake_message.content = '{"recommendations": []}'
    fake_choice = MagicMock()
    fake_choice.message = fake_message
    fake_response.choices = [fake_choice]
    fake_client.chat.completions.create = AsyncMock(return_value=fake_response)

    advisor = OpenAISetupAdvisor(client=fake_client, api_key="sk-test")

    draft = await advisor.ask(_approval())

    # The fake client's chat.completions.create was awaited exactly once —
    # proving the gateway → OpenAIProvider → client.chat.completions
    # chain runs end-to-end.
    fake_client.chat.completions.create.assert_awaited_once()
    fake_client.with_options.assert_called_once_with(max_retries=0)
    assert draft.source == "openai"


@pytest.mark.asyncio
async def test_a_server_with_ai_off_gets_the_built_in_suggestions(monkeypatch):
    """Nothing about the server leaves the bot while its AI switch is off."""
    from core.runtime.ai.gateway import AIGateway
    from services import setup_ai_advisor
    from utils.db import ai as ai_db

    monkeypatch.setenv("AI_ENABLED", "1")
    monkeypatch.setattr(
        ai_db, "get_guild_policy", AsyncMock(return_value={"enabled": False})
    )
    provider = MagicMock(execute=AsyncMock())
    gateway = AIGateway(providers={"openai": provider, "deterministic": provider})
    monkeypatch.setattr(
        setup_ai_advisor._ai_gateway_service, "get_default_gateway", lambda: gateway
    )

    advisor = OpenAISetupAdvisor(api_key="sk-test")
    draft = await advisor.ask(_approval())

    provider.execute.assert_not_awaited()
    assert draft.source == "deterministic"


@pytest.mark.asyncio
@pytest.mark.parametrize("task", ["setup.suggest", "setup.explain"])
async def test_gateway_refuses_unapproved_setup_even_with_override(task):
    from core.runtime.ai.contracts import AIRequest, AIRequestContext, AIScope, AITask
    from core.runtime.ai.gateway import AIGateway

    provider = MagicMock(execute=AsyncMock())
    request = AIRequest(
        context=AIRequestContext(
            task=AITask(task),
            scope=AIScope.ADMIN,
            guild_id=1,
            actor_id=9,
            source="test",
        ),
        system_prompt="test",
        payload={"description": "ORCHID"},
    )
    result = await AIGateway().execute(request, provider_override=provider)
    assert result.degraded
    provider.execute.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [TimeoutError(), RuntimeError("ORCHID")])
async def test_setup_failure_never_retries_or_records_text(monkeypatch, error, caplog):
    import asyncio

    from core.runtime.ai.gateway import AIGateway
    from services import setup_ai_advisor

    monkeypatch.setenv("AI_DEFAULT_PROVIDER", "openai")
    monkeypatch.setenv("AI_FALLBACK_PROVIDER", "anthropic")
    primary = MagicMock(
        execute=AsyncMock(
            side_effect=asyncio.TimeoutError()
            if isinstance(error, TimeoutError)
            else error
        )
    )
    primary.name = "openai"
    fallback = MagicMock(execute=AsyncMock())
    collector = MagicMock()
    gateway = AIGateway(
        providers={"openai": primary, "anthropic": fallback}, collector=collector
    )
    monkeypatch.setattr(
        setup_ai_advisor._ai_gateway_service, "get_default_gateway", lambda: gateway
    )
    draft = await OpenAISetupAdvisor(api_key="fake").ask(_approval())
    primary.execute.assert_awaited_once()
    fallback.execute.assert_not_awaited()
    assert not draft.recommendations
    assert "ORCHID" not in repr(collector.mock_calls) + repr(draft) + caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("latest", [{"enabled": False}, None, RuntimeError("offline")])
async def test_setup_stops_if_routing_cannot_confirm_ai(monkeypatch, latest):
    """The switch can be revoked while the gateway awaits the routing read."""
    from utils.db import ai as ai_db

    policy = AsyncMock(side_effect=[{"enabled": True}, latest])
    monkeypatch.setattr(ai_db, "get_guild_policy", policy)
    client = MagicMock()
    client.with_options.return_value = client
    client.chat.completions.create = AsyncMock()
    advisor = OpenAISetupAdvisor(client=client, api_key="sk-test")

    draft = await advisor.ask(_approval())

    assert policy.await_count == 2
    client.chat.completions.create.assert_not_awaited()
    assert draft.source == "deterministic"


async def test_retired_setup_route_never_sends_approved_content(monkeypatch):
    from datetime import datetime, timezone

    from core.runtime.ai import routing

    monkeypatch.setattr(routing, "_OPENAI_CUTOFF", datetime.min.replace(tzinfo=timezone.utc))
    monkeypatch.setenv("AI_ROUTING_SETUP_SUGGEST", "openai:gpt-4o-mini")
    client = MagicMock()
    draft = await OpenAISetupAdvisor(client=client, api_key="fake").ask(_approval())
    assert not draft.recommendations
    assert "model_retired" in str(draft.dropped)
    assert not client.mock_calls

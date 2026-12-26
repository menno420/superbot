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

from services.guild_snapshot import GuildSnapshot
from services.setup_advisor_payload import approve, build
from services.setup_ai_advisor import OpenAISetupAdvisor


def test_setup_ai_advisor_does_not_import_openai_sdk():
    """Module 1 moves the OpenAI SDK import into the provider package."""
    path = Path(__file__).resolve().parents[3] / "disbot" / "services" / "setup_ai_advisor.py"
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
    snap = GuildSnapshot(guild_id=1, guild_name="X", owner_id=9)

    draft = await advisor.ask(approve(build(snap, (), "x"), snap, 9))

    # The fake client's chat.completions.create was awaited exactly once —
    # proving the gateway → OpenAIProvider → client.chat.completions
    # chain runs end-to-end.
    fake_client.chat.completions.create.assert_awaited_once()
    assert draft.source == "openai"


@pytest.mark.asyncio
async def test_a_server_with_ai_off_gets_the_built_in_suggestions(monkeypatch):
    """Nothing about the server leaves the bot while its AI switch is off."""
    from core.runtime.ai.gateway import AIGateway
    from services import setup_ai_advisor
    from utils.db import ai as ai_db

    monkeypatch.setenv("AI_ENABLED", "1")
    monkeypatch.setattr(ai_db, "get_guild_policy", AsyncMock(return_value={"enabled": False}))
    provider = MagicMock(execute=AsyncMock())
    gateway = AIGateway(providers={"openai": provider, "deterministic": provider})
    monkeypatch.setattr(
        setup_ai_advisor._ai_gateway_service, "get_default_gateway", lambda: gateway
    )

    advisor = OpenAISetupAdvisor(api_key="sk-test")
    snap = GuildSnapshot(guild_id=1, guild_name="X", owner_id=9)
    draft = await advisor.ask(approve(build(snap, (), "x"), snap, 9))

    provider.execute.assert_not_awaited()
    assert draft.source == "deterministic"

"""Three tiers, one default model per provider each."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from core.runtime.ai import routing
from core.runtime.ai.contracts import (
    AIRequest,
    AIRequestContext,
    AIScope,
    AITask,
)
from core.runtime.ai.providers.anthropic_provider import AnthropicProvider
from core.runtime.ai.providers.openai_provider import OpenAIProvider
from core.runtime.ai.routing import AITier, default_model_for, resolve, tier_for
from services.ai_diagnostics_service import list_task_routing
from services.usage_service import _rates_for
from views.ai.diagnostic_embeds import build_routing_embed


@pytest.fixture(autouse=True)
def _environment(monkeypatch):
    for task in AITask:
        monkeypatch.delenv(f"AI_ROUTING_{task.name}", raising=False)
    for tier in AITier:
        monkeypatch.delenv(f"AI_ROUTING_{tier.name}", raising=False)
    monkeypatch.setenv("AI_DEFAULT_PROVIDER", "openai")
    monkeypatch.setenv("AI_ENABLED", "true")
    routing.clear_overrides()


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_every_default_is_one_of_the_tier_models_and_priced(provider):
    models = {default_model_for(provider, task) for task in AITask}
    assert len(models) == 2
    for model in models:
        assert _rates_for((provider, model), 1000)


def test_a_tier_variable_moves_that_tier_only(monkeypatch):
    monkeypatch.setenv("AI_ROUTING_QUICK", "anthropic")

    chat = resolve(AITask.GENERAL_NL_ANSWER)
    setup = resolve(AITask.SETUP_SUGGEST)

    assert (chat.provider, chat.model) == ("anthropic", "claude-haiku-5-5")
    assert (setup.provider, setup.model) == ("openai", "gpt-6.2-sol")
    assert setup.timeout_seconds > chat.timeout_seconds


def test_an_old_task_variable_still_wins_over_its_tier(monkeypatch):
    monkeypatch.setenv("AI_ROUTING_QUICK", "openai")
    monkeypatch.setenv("AI_ROUTING_BTD6_ANSWER", "anthropic")

    assert resolve(AITask.BTD6_ANSWER).provider == "anthropic"
    assert resolve(AITask.HELP_ANSWER).provider == "openai"


@pytest.mark.parametrize(
    ("provider", "old", "task", "new"),
    [
        ("anthropic", "claude-haiku-4-5-20251001", AITask.VIDEO_QA, "claude-haiku-5-5"),
        (
            "anthropic",
            "claude-sonnet-4-6",
            AITask.GENERAL_NL_ANSWER,
            "claude-haiku-5-5",
        ),
        ("anthropic", "claude-sonnet-4-6", AITask.LOGS_TRIAGE, "claude-sonnet-5-6"),
        ("openai", "gpt-5.4-mini", AITask.ADVENTURE_INVENT, "gpt-6.2-sol"),
    ],
)
def test_an_old_model_is_answered_by_its_tier(provider, old, task, new):
    assert routing.usable_model(provider, old, task) == new


def _request(task: AITask) -> AIRequest:
    return AIRequest(
        context=AIRequestContext(task=task, scope=AIScope.SYSTEM),
        system_prompt="Answer.",
        payload={"q": "hi"},
        max_output_tokens=100,
    )


async def test_sol_gets_low_reasoning_and_room_for_it():
    client = MagicMock()
    client.chat.completions.create = AsyncMock(
        return_value=SimpleNamespace(
            choices=[
                SimpleNamespace(message=SimpleNamespace(content="ok", tool_calls=None))
            ],
            usage=None,
        )
    )

    await OpenAIProvider(client=client).execute(
        _request(AITask.LOGS_TRIAGE), model="gpt-6.2-sol"
    )

    sent = client.chat.completions.create.await_args.kwargs
    assert sent["reasoning_effort"] == "low"
    assert sent["store"] is False
    assert sent["max_completion_tokens"] > 100


async def test_sonnet_gets_low_effort_and_room_to_think():
    client = MagicMock()
    client.max_retries = 0
    client.messages.create = AsyncMock(
        return_value=SimpleNamespace(
            content=[SimpleNamespace(type="text", text="ok")],
            stop_reason="end_turn",
            usage=None,
        )
    )

    await AnthropicProvider(client=client).execute(
        _request(AITask.LOGS_TRIAGE), model="claude-sonnet-5-6"
    )

    sent = client.messages.create.await_args.kwargs
    assert sent["output_config"] == {"effort": "low"}
    assert sent["max_tokens"] > 100
    assert "thinking" not in sent


def test_the_routing_screen_shows_three_tiers_and_what_is_set_apart(monkeypatch):
    monkeypatch.setenv("AI_ROUTING_GENERAL_NL_ANSWER", "anthropic")

    embed = build_routing_embed()

    assert [field.name.split(":")[0] for field in embed.fields] == [
        "Quick",
        "Smart",
        "Safety",
    ]
    assert "general.nl_answer" in embed.fields[0].value
    assert "claude-haiku-5-5" in embed.fields[0].value
    assert "help.answer" not in embed.fields[0].value


def test_picture_checks_are_reported_as_they_are_really_called(monkeypatch):
    monkeypatch.setenv("AI_DEFAULT_PROVIDER", "anthropic")

    rows = [
        r for r in list_task_routing() if tier_for(AITask(r["task"])) is AITier.SAFETY
    ]

    assert {(r["provider"], r["model"]) for r in rows} == {("openai", "gpt-6-luna")}

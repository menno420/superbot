"""Policy checks with no provider credentials or real member data."""

from unittest.mock import AsyncMock

import pytest

from core.runtime.ai import gateway, routing
from core.runtime.ai.contracts import (
    AIRequest,
    AIRequestContext,
    AIResponse,
    AIScope,
    AITask,
)
from services import ai_intelligence

TASK = AITask.GENERAL_NL_ANSWER
BASE = routing.RoutingTarget("anthropic", "claude-haiku-4-5", 20)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("What is a knot?", "low"),
        ("Hoe kan ik vissen?", "medium"),
        ("Explain role hierarchy step by step", "high"),
        ("Vertel een verhaal", "medium"),
        ("Which channel is this?", "medium"),
        ("hello", "medium"),
        ("What is history?", "low"),
        ("What is a serverless function?", "low"),
        ("What is a conflict?", "low"),
        ("Wat is een rol?", "medium"),
        ("Hoeveel kanalen zijn er?", "medium"),
        ("Waarom werkt dit niet?", "medium"),
        ("Welke rol-hiërarchie en beperkingen?", "high"),
        ("¿Qué es un nudo?", "low"),
        ("Was ist ein Knoten?", "low"),
        ("Explica paso a paso", "high"),
    ],
)
def test_workload(text, expected):
    workload = routing.classify_workload(text, TASK)
    assert (
        routing.select_level(
            TASK,
            BASE,
            workload,
            "auto",
            "high",
            pinned=False,
            allow_cross_provider=True,
            shadow=True,
        ).level
        == expected
    )


def test_restrictions(monkeypatch):
    def choose(cap="medium", pinned=False, task=TASK):
        return routing.select_level(
            task,
            BASE,
            "reasoning",
            "auto",
            cap,
            pinned=pinned,
            allow_cross_provider=True,
            shadow=True,
        )

    assert choose().reason == "capped"
    assert choose().level == "medium"
    assert choose("auto").target is BASE
    assert choose(pinned=True).target is BASE
    for task in (
        AITask.IMAGE_FIGHT_CHECK,
        AITask.PORTRAIT_CHECK,
        AITask.SETUP_SUGGEST,
        AITask.VIDEO_QA,
    ):
        assert choose(task=task).target is BASE
    monkeypatch.setenv("AI_INTELLIGENCE_LOW_PROFILE", "sol")
    assert choose("low").reason == "invalid_profile"
    assert choose("low").target is BASE
    monkeypatch.setenv("AI_INTELLIGENCE_HIGH_PROFILE", "terra")
    assert choose("high").target.model == "gpt-6.1-terra"
    monkeypatch.setenv("AI_INTELLIGENCE_HIGH_PROFILE", "astra")
    assert choose("high").reason == "invalid_profile"
    monkeypatch.setenv("AI_ROUTING_GENERAL_NL_ANSWER", "openai:gpt-6-luna")
    assert choose().reason == "pinned"


@pytest.mark.parametrize(
    ("rollout", "expected"),
    [("shadow", "anthropic"), ("active", "anthropic"), ("off", "anthropic")],
)
async def test_gateway(monkeypatch, rollout, expected):
    monkeypatch.setenv("AI_DEFAULT_PROVIDER", "anthropic")
    monkeypatch.setenv("AI_INTELLIGENCE_CROSS_PROVIDER_GUILDS", "42")
    monkeypatch.setenv(f"AI_INTELLIGENCE_{rollout.upper()}_GUILDS", "42, 44")
    monkeypatch.setattr(
        gateway.ai_db, "get_guild_policy", AsyncMock(return_value={"enabled": True})
    )
    monkeypatch.setattr(
        ai_intelligence,
        "resolve_mode",
        AsyncMock(return_value=ai_intelligence.Mode("high", "high")),
    )
    monkeypatch.setattr(gateway.funding, "enabled", lambda: True)
    bot = gateway.AIGateway()
    send = AsyncMock(
        return_value=AIResponse(task=TASK, provider=expected, model="test", text="ok")
    )
    monkeypatch.setattr(bot, "_execute_text", send)
    request = AIRequest(
        AIRequestContext(TASK, AIScope.USER, 42, 1),
        "system",
        {"text": "question"},
        workload="fact",
    )
    await bot.execute(request)
    send.assert_awaited_once()
    assert send.await_args.args[0] is request
    assert send.await_args.args[1].provider == expected
    assert routing.intelligence_rollout(4) == "off"
    if rollout == "active":
        monkeypatch.setattr(
            ai_intelligence,
            "resolve_mode",
            AsyncMock(return_value=ai_intelligence.Mode("low", "high")),
        )
        monkeypatch.setattr(gateway.funding, "enabled", lambda: False)
        assert (await bot.execute(request)).fallback_reason == "funding_unconfigured"
        send.assert_awaited_once()


def test_level_does_not_authorize_another_vendor(monkeypatch):
    for ids in ("", "*", "142", "42x"):
        monkeypatch.setenv("AI_INTELLIGENCE_CROSS_PROVIDER_GUILDS", ids)
        assert not routing.cross_provider_allowed(42)
    for level in ("high", "auto"):
        decision = routing.select_level(
            TASK, BASE, "reasoning", level, "high", pinned=False
        )
        assert decision.target is BASE
        assert decision.reason == "provider_restricted"
    assert (
        routing.select_level(TASK, BASE, "fact", "medium", "high", pinned=False).level
        == "medium"
    )


@pytest.mark.parametrize("level", ["low", "medium", "auto"])
@pytest.mark.parametrize(
    "family",
    ["fact", "conversation", "tools", "creative", "game", "troubleshooting", "command"],
)
def test_routine_haiku(level, family):
    decision = routing.select_level(TASK, BASE, family, level, "high", pinned=False)
    assert decision.target.model == "claude-haiku-5-5"
    assert decision.level in ("low", "medium")


@pytest.mark.parametrize("task", [TASK, AITask.BTD6_ANSWER, AITask.PROJMOON_ANSWER])
def test_sol_shadow_only_even_with_consent(task):
    def choose(shadow):
        return routing.select_level(
            task,
            BASE,
            "reasoning",
            "auto",
            "high",
            pinned=False,
            allow_cross_provider=True,
            shadow=shadow,
        )

    assert choose(True).target.model == "gpt-6.2-sol"
    actual = choose(False)
    assert actual.target is BASE and actual.reason == "project_unverified"
    assert (
        routing.select_level(
            task,
            BASE,
            "reasoning",
            "auto",
            "medium",
            pinned=False,
            allow_cross_provider=True,
            shadow=True,
        ).target.model
        == "claude-haiku-5-5"
    )


@pytest.mark.parametrize("text", ["Compare these sources", "Vergelijk bronnen"])
def test_source_comparison_is_local_candidate(text):
    assert routing.classify_workload(text, TASK) == "reasoning"

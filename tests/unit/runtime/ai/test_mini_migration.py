"""Migration gates. Synthetic transport tests do not establish classifier parity."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from core.runtime.ai import funding, gateway, image_fights, image_people, routing
from core.runtime.ai.contracts import AITask
from core.runtime.ai.providers import openai_provider
from services import ai_readiness_service as readiness


def test_migration_requires_specific_operator_choice(monkeypatch):
    for setting in (None, "", "true", "*", "gpt-6.2-sol"):
        if setting is None:
            monkeypatch.delenv("AI_OPENAI_MINI_SUCCESSOR", raising=False)
        else:
            monkeypatch.setenv("AI_OPENAI_MINI_SUCCESSOR", setting)
        for task in AITask:
            if task != AITask.ADVENTURE_INVENT:
                assert routing.default_model_for("openai", task) == routing.LEGACY_MINI
    monkeypatch.setenv("AI_OPENAI_MINI_SUCCESSOR", routing.MINI_SUCCESSOR)
    monkeypatch.setenv("AI_ROUTING_GENERAL_NL_ANSWER", "openai:gpt-4o-mini")
    assert routing.resolve(AITask.GENERAL_NL_ANSWER).model == routing.LEGACY_MINI


def test_only_measured_classifiers_keep_legacy_defaults(monkeypatch):
    monkeypatch.setenv("AI_OPENAI_MINI_SUCCESSOR", routing.MINI_SUCCESSOR)
    legacy = {AITask.IMAGE_FIGHT_CHECK, AITask.PORTRAIT_CHECK}
    assert image_fights.MODEL == image_people.MODEL == routing.LEGACY_MINI
    for task in AITask:
        model = routing.default_model_for("openai", task)
        assert routing.retiring("openai", model) == (task in legacy)
        if task not in legacy and task != AITask.ADVENTURE_INVENT:
            assert model == routing.MINI_SUCCESSOR


@pytest.mark.parametrize("expired", [False, True])
@pytest.mark.parametrize("server", [False, True])
def test_admin_guidance_for_retiring_route(monkeypatch, expired, server):
    pin = "gpt-4o-mini-2024-07-18"
    monkeypatch.setattr(routing, "retired", lambda *_: expired)
    monkeypatch.setenv("AI_ROUTING_GENERAL_NL_ANSWER", "openai:" + pin)
    provider = SimpleNamespace(default_provider="openai", degraded=False)
    policy = SimpleNamespace(
        default_provider="openai" if server else "", default_model=pin if server else ""
    )
    finding = readiness._check_provider_configured(provider, policy)
    assert finding.status == ("error" if expired else "warn")
    assert pin in finding.detail
    assert (
        "!ai settings" if server else "AI_ROUTING_GENERAL_NL_ANSWER"
    ) in finding.detail
    assert policy.default_model == (pin if server else "")


@pytest.mark.parametrize("portrait", [True, False])
@pytest.mark.parametrize(
    "case",
    [
        "clear",
        "denied",
        "missing",
        "model_mismatch",
        "function_call",
        "timeout",
        "cancelled",
        "duplicate",
        "extra",
        "malformed",
        "wrong_type",
        "refused",
        "truncated",
        "multiple",
        "unavailable",
        "retired",
    ],
)
async def test_classifier_cannot_fallback_or_accept_ambiguous_turn(
    monkeypatch, portrait, case
):
    monkeypatch.setenv("AI_ENABLED", "true")
    monkeypatch.setenv("AI_FALLBACK_PROVIDER", "anthropic")
    monkeypatch.setattr(gateway, "retired", lambda *_: case == "retired")
    monkeypatch.setattr(openai_provider, "retired", lambda *_: case == "retired")
    monkeypatch.setattr(funding, "retired", lambda *_: case == "retired")
    data = (
        dict.fromkeys(image_people.POINTS, False)
        if portrait
        else {"kind": "make_believe"}
    )
    key, denied = ("real_person", True) if portrait else ("kind", "other")
    if case == "denied":
        data[key] = denied
    if case == "missing":
        del data[key]
    if case == "extra":
        data["ambiguous"] = True
    if case == "wrong_type":
        data[key] = 0
    text = json.dumps(data)
    if case == "duplicate":
        text = json.dumps({key: denied})[:-1] + "," + text[1:]
    if case == "malformed":
        text = text[:-1]
    msg = SimpleNamespace(content=text, refusal="no" if case == "refused" else None)
    if case == "function_call":
        msg.function_call = SimpleNamespace(name="unexpected", arguments="{}")
    choice = SimpleNamespace(
        message=msg, finish_reason="length" if case == "truncated" else "stop"
    )
    client = MagicMock()
    client.with_options.return_value = client
    create = AsyncMock(
        return_value=SimpleNamespace(
            model="unexpected"
            if case == "model_mismatch"
            else "gpt-4o-mini-2024-07-18",
            choices=[choice] * (2 if case == "multiple" else 1),
        )
    )
    if case == "unavailable":
        create.side_effect = RuntimeError("offline")
    if case == "timeout":
        create.side_effect = asyncio.TimeoutError()
    if case == "cancelled":
        create.side_effect = asyncio.CancelledError()
    client.chat.completions.create = create
    other = SimpleNamespace(name="anthropic", execute=AsyncMock())
    ai = gateway.AIGateway(
        providers={
            "openai": openai_provider.OpenAIProvider(client=client),
            "anthropic": other,
        }
    )
    check = ai.is_invented_character if portrait else ai.is_make_believe_fight
    if case == "cancelled":
        with pytest.raises(asyncio.CancelledError):
            await check("an adult knight", 1)
    else:
        assert await check("an adult knight", 1) is (case == "clear")
    assert create.await_count == (0 if case == "retired" else 1)
    other.execute.assert_not_awaited()


@pytest.mark.parametrize("source", ["server", "task", "default", "approved"])
async def test_cutoff_protects_real_dispatch_and_never_rewrites_pins(
    monkeypatch, source
):
    from datetime import date
    from core.runtime.ai.contracts import (
        AIRequest,
        AIRequestContext,
        AIResponseMode,
        AIScope,
    )

    task = AITask.GENERAL_NL_ANSWER
    monkeypatch.setenv("AI_ENABLED", "true")
    monkeypatch.setenv("AI_DEFAULT_PROVIDER", "openai")
    monkeypatch.setenv("AI_FALLBACK_PROVIDER", "anthropic")
    monkeypatch.setattr(
        gateway,
        "retired",
        lambda provider, model: routing.retired(provider, model, date(2027, 1, 14)),
    )
    if source != "default":
        monkeypatch.setenv("AI_OPENAI_MINI_SUCCESSOR", "gpt-6-luna")
    else:
        monkeypatch.delenv("AI_OPENAI_MINI_SUCCESSOR", raising=False)
    policy = {"enabled": True}
    if source == "server":
        policy["default_model"] = "gpt-4o-mini-2024-07-18"
    if source == "task":
        monkeypatch.setenv("AI_ROUTING_GENERAL_NL_ANSWER", "openai:gpt-4o-mini")
    monkeypatch.setattr(
        gateway.ai_db, "get_guild_policy", AsyncMock(return_value=policy.copy())
    )
    primary = SimpleNamespace(name="openai", execute=AsyncMock(return_value="ok"))
    other = SimpleNamespace(name="anthropic", execute=AsyncMock())
    bot = gateway.AIGateway(providers={"openai": primary, "anthropic": other})
    response = await bot.execute(
        AIRequest(
            AIRequestContext(task, AIScope.USER, 42, 1),
            "system",
            {"text": "question"},
            mode=AIResponseMode.TEXT,
        )
    )
    if source == "approved":
        assert response.text == "ok" and response.model == "gpt-6-luna"
    else:
        primary.execute.assert_not_awaited()
        assert response.fallback_reason == "model_retired"
    other.execute.assert_not_awaited()
    assert gateway.ai_db.get_guild_policy.return_value == policy

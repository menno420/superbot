"""OpenAI shuts gpt-4o-mini (and gpt-4o, gpt-4.1) down on 14 January 2027."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from core.runtime.ai import gateway as gateway_module
from core.runtime.ai import image_fights, image_people, routing
from core.runtime.ai.contracts import (
    AIRequest,
    AIRequestContext,
    AIResponseMode,
    AIScope,
    AITask,
    AIToolSpec,
)
from core.runtime.ai.gateway import AIGateway
from core.runtime.ai.providers.openai_provider import OpenAIProvider

CHECKS = (AITask.IMAGE_FIGHT_CHECK, AITask.PORTRAIT_CHECK)
RETIRING = (
    "gpt-4o-mini",
    "gpt-4o-mini-2024-07-18",
    "gpt-4o",
    "gpt-4.1",
    "gpt-4.1-mini-2025-04-14",
    " GPT-4o-Mini ",
    "ft:gpt-4o-mini-2024-07-18:org:label:abc",
)


def _clock(monkeypatch, *when: int) -> None:
    class _Now(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(*when, tzinfo=timezone.utc)

    monkeypatch.setattr(routing, "datetime", _Now)


@pytest.fixture(autouse=True)
def _environment(monkeypatch):
    monkeypatch.setenv("AI_ENABLED", "true")
    for task in AITask:
        monkeypatch.delenv(f"AI_ROUTING_{task.name}", raising=False)
    monkeypatch.delenv("AI_FALLBACK_PROVIDER", raising=False)
    routing.clear_overrides()
    _clock(monkeypatch, 2027, 1, 15)


def _client(content: str = "hello") -> MagicMock:
    message = SimpleNamespace(content=content, tool_calls=None)
    client = MagicMock()
    client.chat.completions.create = AsyncMock(
        return_value=SimpleNamespace(
            choices=[SimpleNamespace(message=message)], usage=None
        )
    )
    client.with_options.return_value = client
    return client


def _request(task: AITask = AITask.HELP_ANSWER, guild_id=None, **extra) -> AIRequest:
    return AIRequest(
        context=AIRequestContext(task=task, scope=AIScope.SYSTEM, guild_id=guild_id),
        system_prompt="Answer.",
        payload={"q": "hi"},
        max_output_tokens=20,
        **extra,
    )


def _gateway(client) -> AIGateway:
    return AIGateway(providers={"openai": OpenAIProvider(client=client)})


def _sent(client) -> dict:
    return client.chat.completions.create.await_args.kwargs


@pytest.mark.parametrize("task", [t for t in AITask if t not in CHECKS])
def test_no_ordinary_task_defaults_to_a_retiring_model(task):
    assert routing.default_model_for("openai", task) not in routing._RETIRING


@pytest.mark.parametrize("chosen", RETIRING)
@pytest.mark.parametrize("day", [(2026, 12, 29), (2027, 1, 15)])
async def test_a_retiring_choice_is_answered_by_luna(monkeypatch, chosen, day):
    _clock(monkeypatch, *day)
    monkeypatch.setenv("AI_ROUTING_HELP_ANSWER", f"openai:{chosen}")
    client = _client()

    response = await _gateway(client).execute(_request())

    assert not response.degraded
    assert response.model == "gpt-6-luna"
    assert _sent(client)["model"] == "gpt-6-luna"


async def test_a_servers_stored_choice_is_answered_by_luna(monkeypatch):
    monkeypatch.setattr(
        gateway_module.ai_db,
        "get_guild_policy",
        AsyncMock(
            return_value={
                "enabled": True,
                "default_provider": "openai",
                "default_model": "gpt-4o-mini",
            }
        ),
    )
    client = _client()

    response = await _gateway(client).execute(_request(guild_id=1))

    assert not response.degraded
    assert _sent(client)["model"] == "gpt-6-luna"


async def test_luna_tools_are_sent_without_reasoning():
    client = _client()
    provider = OpenAIProvider(client=client)
    tool = AIToolSpec(
        name="look_up",
        description="Look up.",
        parameters={"type": "object", "properties": {}},
    )

    await provider.execute(
        _request(tools=(tool,)), model="gpt-4o-mini", dispatch=AsyncMock()
    )

    sent = _sent(client)
    assert sent["model"] == "gpt-6-luna"
    assert sent["tools"][0]["function"]["name"] == "look_up"
    assert sent["reasoning_effort"] == "none"
    assert sent["store"] is False
    assert sent["max_completion_tokens"] == 20
    assert "max_tokens" not in sent


async def test_other_models_get_no_reasoning_setting():
    client = _client()

    await OpenAIProvider(client=client).execute(_request(), model="gpt-5.4-mini")

    assert "reasoning_effort" not in _sent(client)


@pytest.mark.parametrize("module", [image_fights])
@pytest.mark.parametrize(
    ("day", "calls"), [((2027, 1, 13, 23, 59), 1), ((2027, 1, 14), 0)]
)
async def test_a_safety_check_is_never_moved_and_closes_at_the_shutdown(
    monkeypatch, module, day, calls
):
    _clock(monkeypatch, *day)
    client = _client("{}")
    request = module.question("a fox", 1)
    monkeypatch.setattr(
        gateway_module.ai_db,
        "get_guild_policy",
        AsyncMock(return_value={"enabled": True}),
    )
    ai = _gateway(client)

    response = await ai.execute(
        request,
        provider_override=ai.get_provider("openai"),
        model_override=module.MODEL,
    )

    assert client.chat.completions.create.await_count == calls
    assert not module.is_yes(response)
    if calls:
        assert _sent(client)["model"] == "gpt-4o-mini"
    else:
        assert response.fallback_reason == "model_retired"


async def test_after_the_shutdown_even_a_yes_is_not_asked_for():
    client = _client('{"kind": "make_believe"}')
    ai = _gateway(client)

    assert await ai.is_make_believe_fight("a knight and a dragon", 1) is False
    client.chat.completions.create.assert_not_awaited()


async def test_the_portrait_check_goes_to_the_measured_luna_model(monkeypatch):
    monkeypatch.setattr(
        gateway_module.ai_db,
        "get_guild_policy",
        AsyncMock(return_value={"enabled": True}),
    )
    clear = "{" + ", ".join(f'"{p}": false' for p in image_people.POINTS) + "}"
    client = _client(clear)

    assert await _gateway(client).is_invented_character("a fox", 1) is True
    assert _sent(client)["model"] == "gpt-6-luna"
    assert _sent(client)["reasoning_effort"] == "none"
    client.with_options.assert_called_once_with(max_retries=0)


async def test_a_direct_adapter_call_cannot_reach_a_closed_check():
    client = _client()

    with pytest.raises(routing.ModelPolicyError):
        await OpenAIProvider(client=client).execute(
            _request(AITask.IMAGE_FIGHT_CHECK, mode=AIResponseMode.TEXT),
            model="gpt-4o-mini",
        )
    client.chat.completions.create.assert_not_awaited()


@pytest.mark.parametrize("module", [image_fights, image_people])
async def test_a_safety_check_is_never_retried_by_the_sdk(monkeypatch, module):
    _clock(monkeypatch, 2027, 1, 13)
    client = _client("{}")

    await OpenAIProvider(client=client).execute(
        module.question("a fox", 1), model=module.MODEL
    )

    client.with_options.assert_called_once_with(max_retries=0)

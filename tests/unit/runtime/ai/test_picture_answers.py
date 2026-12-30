"""A picture's way from the message to each provider, and back as an answer."""

from __future__ import annotations

import base64
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from core.runtime.ai import natural_language_stage as stage
from core.runtime.ai.contracts import (
    AIImage,
    AIRequest,
    AIRequestContext,
    AIScope,
    AITask,
)
from core.runtime.ai.gateway import AIGateway
from core.runtime.ai.providers.anthropic_provider import AnthropicProvider
from core.runtime.ai.providers.openai_provider import OpenAIProvider
from services import ai_gateway, ai_pictures
from tests.unit.runtime.ai.test_natural_language_stage import (
    _make_allowed_decision,
    _make_ctx,
    _make_message,
    _make_response,
    stub_services,  # noqa: F401 — a fixture
)

# ruff: noqa: S101, F811

STILL = AIImage(b"one", "Picture 1")
FRAME = AIImage(b"two", "Picture 2, moment 1 of 4", detailed=False)


def _request(*images):
    return AIRequest(
        context=AIRequestContext(task=AITask.GENERAL_NL_ANSWER, scope=AIScope.USER),
        system_prompt="sys",
        payload={"text": "what is this?"},
        images=images,
    )


def _openai():
    message = SimpleNamespace(content="a cat", tool_calls=None)
    create = AsyncMock(
        return_value=SimpleNamespace(choices=[SimpleNamespace(message=message)])
    )
    client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))
    )
    def with_options(*, max_retries):
        assert max_retries == 0
        return client

    client.with_options = with_options
    return OpenAIProvider(client=client), create


def _anthropic():
    block = SimpleNamespace(type="text", text="a cat")
    create = AsyncMock(return_value=SimpleNamespace(content=[block]))
    return AnthropicProvider(
        client=SimpleNamespace(messages=SimpleNamespace(create=create))
    ), create


@pytest.mark.parametrize("make", [_openai, _anthropic])
async def test_without_pictures_the_request_is_what_it_always_was(make):
    provider, create = make()
    await provider.execute(_request(), model="m")
    assert (
        create.await_args.kwargs["messages"][-1]["content"]
        == '{"text": "what is this?"}'
    )


async def test_openai_gets_the_picture_before_the_words():
    provider, create = _openai()
    assert await provider.execute(_request(STILL, FRAME), model="m") == "a cat"
    content = create.await_args.kwargs["messages"][-1]["content"]
    assert [part["type"] for part in content] == ["text", "image_url"] * 2 + ["text"]
    encoded = base64.b64encode(b"one").decode()
    assert content[1]["image_url"] == {
        "url": f"data:image/jpeg;base64,{encoded}",
        "detail": "high",
    }
    assert content[3]["image_url"]["detail"] == "low"


async def test_claude_gets_the_picture_before_the_words():
    provider, create = _anthropic()
    assert await provider.execute(_request(STILL), model="m") == "a cat"
    content = create.await_args.kwargs["messages"][-1]["content"]
    assert content[1] == {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": "image/jpeg",
            "data": base64.b64encode(b"one").decode(),
        },
    }
    assert content[-1]["type"] == "text"


async def test_the_gateway_passes_pictures_on():
    provider, create = _openai()
    await AIGateway().execute(_request(STILL), provider_override=provider)
    assert len(create.await_args.kwargs["messages"][-1]["content"]) == 3


@pytest.fixture
def chat(monkeypatch, stub_services):
    """One message through the real stage, with the provider's answers scripted."""

    async def run(message, *answers, sees=True, seen=(STILL,)):
        requests = []
        script = list(answers)

        async def execute(request, **_kwargs):
            requests.append(request)
            return script.pop(0)

        monkeypatch.setattr(ai_gateway, "execute", execute)
        monkeypatch.setattr(
            stage.ai_natural_language_policy,
            "resolve",
            AsyncMock(return_value=replace(_make_allowed_decision(), sees_images=sees)),
        )
        look = AsyncMock(
            return_value=ai_pictures.Pictures(tuple(seen), "NOTE")
            if sees
            else ai_pictures.unseen("switched off")
        )
        monkeypatch.setattr(ai_pictures, "look", look)
        ctx = _make_ctx(message)
        ctx.bot.user.id = 7
        await stage.AINaturalLanguageStage().process(ctx)
        return requests

    return run


def _with_picture(content="what is this?", *, mentioned=True):
    message = _make_message()
    message.content = content
    message.attachments = [SimpleNamespace(content_type="image/png", filename="a.png")]
    message.mentions = [SimpleNamespace(id=7)] if mentioned else []
    return message


async def test_the_answer_uses_the_picture(chat):
    message = _with_picture()
    (request,) = await chat(message, _make_response(text="a cat"))
    assert request.images == (STILL,)
    assert request.system_prompt.endswith("NOTE")
    message.channel.send.assert_awaited()


@pytest.mark.parametrize("content", ["", "<@7>"])
async def test_a_picture_without_words_is_a_question(chat, content):
    (request,) = await chat(_with_picture(content), _make_response(text="a cat"))
    assert request.images
    asked = stage.ai_instruction_service.assemble.await_args.kwargs["user_message"]
    assert asked == "What do you see in this picture?"


async def test_a_picture_without_words_or_mention_is_left_alone(chat):
    assert await chat(_with_picture("", mentioned=False)) == []


@pytest.mark.parametrize("content", ["", "<@7>"])
async def test_switched_off_a_picture_without_words_is_explained(chat, content):
    message = _with_picture(content)
    assert await chat(message, sees=False) == []
    said = message.channel.send.await_args.args[0]
    assert "switched off in this server" in said


@pytest.mark.parametrize("content", ["", "<@7>"])
@pytest.mark.parametrize("sees", [True, False])
async def test_only_a_video_is_explained(chat, content, sees):
    message = _with_picture(content)
    message.attachments = [SimpleNamespace(content_type="video/mp4", filename="a.mp4")]
    assert await chat(message, sees=sees) == []
    assert "can't open a video" in message.channel.send.await_args.args[0]

    message = _with_picture("", mentioned=False)
    message.attachments = [SimpleNamespace(content_type="video/mp4", filename="a.mp4")]
    assert await chat(message, sees=sees) == []
    message.channel.send.assert_not_awaited()


async def test_a_model_that_takes_no_pictures_still_answers_the_words(chat):
    refused = _make_response(
        text=None, degraded=True, fallback_reason="vision:provider_rejected"
    )
    first, second = await chat(_with_picture(), refused, _make_response(text="hi"))
    assert first.images
    assert not second.images
    assert "can not see" in second.system_prompt


async def test_after_a_timeout_nobody_waits_twice(chat):
    late = _make_response(text=None, degraded=True, fallback_reason="timeout:20.0s")
    assert len(await chat(_with_picture(), late)) == 1


async def test_names_read_from_a_picture_are_not_called_unfounded(chat, monkeypatch):
    from services import btd6_grounding_service

    check = MagicMock(return_value=True)
    monkeypatch.setattr(btd6_grounding_service, "general_path_should_verify", check)
    message = _with_picture()
    assert (
        len(await chat(message, _make_response(text="The Glaive Lord is there"))) == 1
    )
    check.assert_not_called()


async def test_image_only_failure_is_explained_without_a_provider(
    stub_services, monkeypatch
):
    message = _with_picture("")
    monkeypatch.setattr(
        stage.ai_natural_language_policy,
        "resolve",
        AsyncMock(return_value=replace(_make_allowed_decision(), sees_images=True)),
    )
    monkeypatch.setattr(
        ai_pictures,
        "look",
        AsyncMock(
            return_value=ai_pictures.Pictures(
                outcomes=(
                    ai_pictures.PictureOutcome(1, "attachment", "too_large", "prepare"),
                )
            )
        ),
    )
    execute = AsyncMock()
    monkeypatch.setattr(ai_gateway, "execute", execute)
    ctx = _make_ctx(message)
    ctx.bot.user.id = 7
    await stage.AINaturalLanguageStage().process(ctx)
    assert "8 MiB" in message.channel.send.await_args.args[0]
    execute.assert_not_awaited()
    assert len(stub_services) == 1


@pytest.mark.parametrize(
    "reason",
    ["vision:provider_unavailable", "vision:disabled", "vision:provider_error"],
)
async def test_no_retry_after_permission_or_provider_failure(chat, reason):
    msg = _with_picture()
    assert (
        len(
            await chat(
                msg, _make_response(text=None, degraded=True, fallback_reason=reason)
            )
        )
        == 1
    )
    msg.channel.send.assert_awaited_once()


async def test_no_retry_after_haiku_terminal_stop(chat):
    denied = _make_response(text=None, degraded=True, fallback_reason="model_policy")
    assert len(await chat(_with_picture(), denied)) == 1


@pytest.mark.parametrize("make", [_openai, _anthropic])
async def test_revocation_after_gateway_admission_prevents_client_submission(make):
    from core.runtime.ai.contracts import VisualSourceChangedError

    provider, create = make()
    request = replace(_request(STILL), source_current=lambda: False)
    with pytest.raises(VisualSourceChangedError):
        await provider.execute(request, model="m")
    create.assert_not_awaited()


@pytest.mark.parametrize("when", ["ownership", "policy", "ticket", "cancel"])
async def test_request_is_watched_before_visual_resolution(monkeypatch, stub_services, when):
    import asyncio

    from services import ai_conversation_service as memory

    msg = _with_picture()
    ctx = _make_ctx(msg)
    ctx.bot.user.id = 7
    key = msg.guild.id, msg.channel.id
    policy = replace(_make_allowed_decision(), sees_images=True)
    resolve = AsyncMock(return_value=policy)
    monkeypatch.setattr(stage.ai_natural_language_policy, "resolve", resolve)
    look, execute = AsyncMock(), AsyncMock()
    monkeypatch.setattr(ai_pictures, "look", look)
    monkeypatch.setattr(ai_gateway, "execute", execute)

    async def interrupt(*args):
        assert msg.id in memory._SCANS[key].values()
        if when == "cancel":
            raise asyncio.CancelledError
        memory.invalidate(*key, {msg.id})
        return policy if when == "policy" else False

    fault = AsyncMock(side_effect=interrupt)
    if when == "ownership":
        monkeypatch.setattr(stage, "_owned_by_another_feature", fault)
    elif when == "ticket":
        monkeypatch.setattr(stage, "_is_ticket_channel", fault)
    else:
        monkeypatch.setattr(stage.ai_natural_language_policy, "resolve", fault)

    if when == "cancel":
        with pytest.raises(asyncio.CancelledError):
            await stage.AINaturalLanguageStage().process(ctx)
    else:
        await stage.AINaturalLanguageStage().process(ctx)
    fault.assert_awaited_once()
    look.assert_not_awaited()
    execute.assert_not_awaited()
    msg.channel.send.assert_not_awaited()
    assert key not in memory._SCANS

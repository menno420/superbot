"""Asking the AI for a picture: one request, the bot's own words, the member's id."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from core.runtime.ai import natural_language_stage as nls
from core.runtime.ai.contracts import AIResponse, AIScope, ToolRequirementMode
from core.runtime.ai.image_contracts import GeneratedImage, ImageProfile, ImageResult
from services import ai_orchestration_policy as orch
from services import ai_tools
from tests.unit.runtime.ai.test_ai_orchestration_wiring import _DEFAULT, _built
from utils.picture_requests import asks_for_picture
from views.ai import image_generation as ui


@pytest.mark.parametrize(
    "text",
    [
        "make me a picture of a castle",
        "Can you draw a picture of my cat?",
        "please generate an image with two moons",
        "maak een plaatje van een draak",
        "teken een afbeelding met een kasteel",
    ],
)
def test_a_plain_request(text):
    assert asks_for_picture(text)


@pytest.mark.parametrize(
    "text",
    [
        "how do I make a picture of a cat",
        "can you make pictures?",
        "nice picture of a cat",
        "don't make a picture of me",
        "why did you make that image of him",
        "make a team",
        "maak geen plaatje van mij",
    ],
)
def test_no_request(text):
    assert not asks_for_picture(text)


def _stack(text):
    return SimpleNamespace(
        render_system_prompt=lambda: "system",
        render_payload_text=lambda: text,
        user_message=text,
    )


@pytest.fixture
def asked(monkeypatch):
    seen = {}

    async def resolve(ctx, *, dry_run=False):
        return _DEFAULT

    async def execute(request, *, tool_handlers=None):
        seen.update(request=request, handlers=tool_handlers or {})
        return AIResponse(task=request.context.task, provider="x", model="m", text="ok")

    for name in ("AI_ENABLED", "AI_TOOLS_ENABLED", "AI_IMAGE_GENERATION_ENABLED"):
        monkeypatch.setenv(name, "1")
    monkeypatch.delenv("AI_IMAGE_GENERATION_TEST_GUILD_ID", raising=False)
    monkeypatch.setattr(orch, "resolve", resolve)
    monkeypatch.setattr("services.ai_gateway.execute", execute)
    return seen


def _ctx():
    message = SimpleNamespace(
        guild=MagicMock(), author=MagicMock(), channel=MagicMock()
    )
    return SimpleNamespace(message=message, bot=None)


async def test_one_request_and_the_bots_own_words(asked):
    events = []
    await nls._invoke_gateway(
        _stack("make a picture of a cat"), _built(), _ctx(), tool_events=events
    )
    choice = asked["request"].tool_choice
    assert (choice.mode, choice.tool_name) == (
        ToolRequirementMode.REQUIRED_TOOL,
        "make_picture",
    )
    use = asked["handlers"]["make_picture"]
    assert (await use({"description": "a cat: orange", "quality": "quality"}))[
        "accepted"
    ] is True
    assert (await use({"description": "another"}))["accepted"] is False
    assert nls._wanted_picture(events) == ("quality", "a cat: orange")
    assert (
        nls._truthful_reply_text("Here is your picture!", events) == nls.PICTURE_REPLY
    )
    asked["handlers"].start_again()
    assert nls._wanted_picture(events) is None


async def test_no_second_picture_for_a_second_try_at_the_words(asked):
    await nls._invoke_gateway(
        _stack("make a picture of a cat"),
        _built(),
        _ctx(),
        tool_events=[],
        grounding_constraint="x",
    )
    assert "make_picture" not in asked["handlers"]


async def test_other_talk_leaves_the_model_free(asked):
    await nls._invoke_gateway(_stack("nice picture"), _built(), _ctx(), tool_events=[])
    assert asked["request"].tool_choice.mode is ToolRequirementMode.AUTO


def _names():
    registry = ai_tools.build_registry(
        scope=AIScope.USER,
        guild_id=1,
        actor_id=2,
        guild=MagicMock(),
        member=MagicMock(),
        channel=MagicMock(),
    )
    return {spec.name for spec in registry.specs}


def test_the_switches_decide_whether_the_model_hears_of_it(asked, monkeypatch):
    assert "make_picture" in _names()
    monkeypatch.setenv("AI_IMAGE_GENERATION_TEST_GUILD_ID", "9")
    assert "make_picture" not in _names()
    monkeypatch.delenv("AI_IMAGE_GENERATION_TEST_GUILD_ID")
    monkeypatch.setenv("AI_IMAGE_GENERATION_ENABLED", "0")
    assert "make_picture" not in _names()


async def test_an_empty_request_is_not_accepted():
    assert (await ai_tools._make_picture({"description": " "}))["accepted"] is False
    taken = await ai_tools._make_picture({"description": "x" * 5000, "quality": "huge"})
    assert len(taken["description"]) == 2048 and taken["quality"] == "quick"


MAY = discord.Permissions(send_messages=True, attach_files=True)


def _message(member=MAY):
    channel = MagicMock(spec=discord.TextChannel, id=9)
    channel.send = AsyncMock()
    author = MagicMock(spec=discord.Member, id=3, display_name="Rose")
    author.name = "rose"
    guild = SimpleNamespace(id=2, me=object())
    channel.permissions_for = lambda who: member if who is author else MAY
    return SimpleNamespace(id=77, guild=guild, author=author, channel=channel)


async def _deliver(monkeypatch, result, message):
    run = AsyncMock(side_effect=[result])
    monkeypatch.setattr(ui.ai_gateway, "execute_image", run)
    reply = SimpleNamespace(edit=AsyncMock())
    await ui.deliver_requested(message, reply, ImageProfile.QUICK, "a cat")
    return run, reply


async def test_the_picture_counts_for_the_member_who_wrote(monkeypatch):
    message = _message()
    done = ImageResult(
        "success", GeneratedImage(b"pixels", "image/jpeg", "model"), 1000
    )
    run, reply = await _deliver(monkeypatch, done, message)
    request = run.await_args.args[0]
    assert (request.request_id, request.guild_id, request.user_id, request.prompt) == (
        77,
        2,
        3,
        "a cat",
    )
    assert (
        "asked for by Rose (`@rose`)"
        in message.channel.send.await_args.kwargs["content"]
    )
    reply.edit.assert_not_awaited()


@pytest.mark.parametrize(
    "result,words",
    [
        (ImageResult("blocked"), "safety"),
        (ImageResult("member_limit"), "of today"),
        (ImageResult("server_limit"), "This server"),
        (RuntimeError("secret"), "temporarily unavailable"),
    ],
)
async def test_no_picture_is_said_honestly(monkeypatch, result, words):
    message = _message()
    _, reply = await _deliver(monkeypatch, result, message)
    assert words in reply.edit.await_args.kwargs["content"]
    message.channel.send.assert_not_awaited()


async def test_undelivered_is_said_and_not_tried_again(monkeypatch):
    message = _message()
    message.channel.send.side_effect = discord.Forbidden(
        MagicMock(status=403, reason="x"), "x"
    )
    done = ImageResult(
        "success", GeneratedImage(b"pixels", "image/jpeg", "model"), 1000
    )
    run, reply = await _deliver(monkeypatch, done, message)
    run.assert_awaited_once()
    assert "could not deliver" in reply.edit.await_args.kwargs["content"]


async def test_a_member_who_may_not_post_pictures_gets_none(monkeypatch):
    message = _message(member=discord.Permissions(send_messages=True))
    run, reply = await _deliver(monkeypatch, None, message)
    run.assert_not_awaited()
    assert "You need permission" in reply.edit.await_args.kwargs["content"]


async def test_the_event_returns_at_once(monkeypatch):
    started = asyncio.Event()
    monkeypatch.setattr(
        ui, "deliver_requested", AsyncMock(side_effect=lambda *_: started.set())
    )
    await ui.on_picture_requested(
        message=_message(), reply=None, profile="quick", prompt="a cat"
    )
    await asyncio.wait_for(started.wait(), 2)
    assert ui.deliver_requested.await_args.args[2] is ImageProfile.QUICK


async def test_the_ai_remembers_that_there_was_no_picture(monkeypatch):
    # Seen live: asked later, it said it had made the picture that was refused.
    memory = ui.ai_conversation_service
    memory._reset_for_tests()
    await _deliver(monkeypatch, ImageResult("blocked"), _message())
    turn = memory.recent_turns(2, 9, window_minutes=5, min_floor=1, limit=5)[-1]
    assert turn.role == "assistant"
    assert turn.text.startswith("No picture was posted") and "safety" in turn.text
    assert "a cat" not in turn.text


@pytest.mark.parametrize(
    "text,draw",
    [
        ("Draw this", True),
        ("Recreate this", True),
        ("Recreate it", True),
        ("Recreate this image then", True),
        ("Please recreate what u see!", True),
        ("Generate me this recreated", True),
        ("Recreate this bug", False),
        ("Recreate this as a video", False),
        ("Recreate this, never mind", False),
        ("Recreate this if you can", False),
        ("Why can't you recreate this?", False),
        ('"Recreate this"', False),
        ("> recreate this", False),
        ("Draw this, cancel that", False),
        ("Turn this into a video", False),
        ("Turn my profile picture into a painting", True),
        ("Maak een tekening, laat maar", False),
        ("Turn my avatar into a fantasy character", True),
        ("Make the background blue", True),
        ("Maak een tekening van dit personage", True),
        ("Generate an image of my avatar", True),
        ("Can you see this?", False),
        ("Don't draw this", False),
        ("What does it say?", False),
        ("Draw attention to the problem", False),
        ('He said "make a picture of a castle"', False),
    ],
)
async def test_visual_tool_uses_only_current_unwrapped_request(asked, text, draw):
    from core.runtime.ai.contracts import AIImage
    from core.runtime.ai.safety import wrap_untrusted_text
    from services import ai_pictures

    ctx = _ctx()
    ctx.bot = SimpleNamespace(user=SimpleNamespace(id=7))
    ctx.message.content = "<@7> " + text
    picture = ai_pictures.Pictures((AIImage(b"pixels", "Picture 1"),))
    stack = _stack(wrap_untrusted_text(text, kind="current_user_message"))
    await nls._invoke_gateway(stack, _built(), ctx, tool_events=[], pictures=picture)
    request = asked["request"]
    assert "An earlier guess or refusal" in request.system_prompt
    assert ("Do not invent a policy" in request.system_prompt) == (not draw)
    assert (request.tool_choice.tool_name == "make_picture") == draw
    assert ("make_picture" in asked["handlers"]) == draw
    assert any(s.name == "make_picture" for s in request.tools) == draw


@pytest.mark.parametrize("partial", [True, False])
async def test_failed_reference_cannot_start_paid_redraw(asked, partial):
    from services import ai_pictures
    from core.runtime.ai.contracts import AIImage

    pictures = ai_pictures.Pictures(
        (AIImage(b"x", "Picture 1"),) if partial else (),
        outcomes=(ai_pictures.PictureOutcome(2, "attachment", "invalid", "decode"),),
    )
    await nls._invoke_gateway(
        _stack("make a picture of this"),
        _built(),
        _ctx(),
        tool_events=[],
        pictures=pictures,
    )
    assert "make_picture" not in asked["handlers"]
    assert "Draw this" not in asked["request"].system_prompt
    assert all(s.name != "make_picture" for s in asked["request"].tools)


def test_discord_asset_credentials_removed_before_provider_or_review_log():
    from core.runtime.ai.redaction import redact_text

    result = redact_text(
        "see https://cdn.discordapp.com/attachments/123/456/a.png?ex=one&hm=secret here"
    )
    assert result.value == "see [Discord attachment] here"


async def test_recreation_cannot_dispatch_without_pixels(asked):
    ctx = _ctx()
    ctx.message.content = "Recreate what you see"
    await nls._invoke_gateway(
        _stack(ctx.message.content), _built(), ctx, tool_events=[]
    )
    assert "make_picture" not in asked["handlers"]
    assert all(s.name != "make_picture" for s in asked["request"].tools)

"""Discord entry points use the same gateway and never expose blocked images."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import discord
import pytest

from cogs.ai_cog import AICog
from core.runtime.ai.image_contracts import GeneratedImage, ImageProfile, ImageResult
from views.ai import image_generation as ui
from views.ai.panel import AIPanelView


MAY_POST = discord.Permissions(send_messages=True, attach_files=True)


def interaction(member=MAY_POST, bot=MAY_POST):
    channel = Mock(spec=discord.abc.Messageable)
    channel.send = AsyncMock(return_value=SimpleNamespace(id=4))
    return SimpleNamespace(
        id=1, guild_id=2, user=SimpleNamespace(id=3, name="rose", display_name="Rose"),
        permissions=member, app_permissions=bot,
        channel=channel,
        response=SimpleNamespace(is_done=Mock(side_effect=[False, True]), defer=AsyncMock(), send_modal=AsyncMock(), send_message=AsyncMock()),
        edit_original_response=AsyncMock(),
        followup=SimpleNamespace(send=AsyncMock(return_value=SimpleNamespace(id=4))),
    )


@pytest.mark.parametrize("name,profile", [
    ("quick", ImageProfile.QUICK), ("quality", ImageProfile.QUALITY),
])
async def test_slash_registration_and_callback(monkeypatch, name, profile):
    commands = {cmd.name: cmd for cmd in AICog.imagine_app_group.commands}
    assert set(commands) == {"quick", "quality", "usage"}
    cmd = commands[name]
    assert cmd.parameters[0].min_value == 1
    assert cmd.parameters[0].max_value == 2048
    run = AsyncMock()
    monkeypatch.setattr(ui, "submit_image", run)
    event = interaction()
    await cmd.callback(None, event, "library")
    run.assert_awaited_once_with(event, profile, "library")


@pytest.mark.parametrize("profile", list(ImageProfile))
async def test_successful_delivery(monkeypatch, profile):
    event = interaction()
    run = AsyncMock(return_value=ImageResult("success", GeneratedImage(b"pixels", "image/jpeg", "model"), 1234))
    monkeypatch.setattr(ui.ai_gateway, "execute_image", run)
    await ui.submit_image(event, profile, "library")
    event.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    request = run.await_args.args[0]
    assert (request.request_id, request.guild_id, request.user_id, request.profile) == (1, 2, 3, profile)
    response = event.channel.send.await_args.kwargs
    assert response["file"].filename == f"superbot-{profile.value}.jpg"
    assert "reference" not in response
    assert "ephemeral" not in response
    assert "1.2s" in response["content"]
    assert "asked for by Rose (`@rose`)" in response["content"]
    mentions = response["allowed_mentions"]
    assert not (mentions.users or mentions.roles or mentions.everyone or mentions.replied_user)
    assert event.edit_original_response.await_count == 1
    assert event.edit_original_response.await_args.kwargs["content"] == "Image posted in this channel."
    event.channel.send.assert_awaited_once()
    event.followup.send.assert_not_awaited()


@pytest.mark.parametrize(
    ("refused", "said"),
    [("description", "gore"), ("fight", "a knight and a dragon"), ("picture", "Your description was fine")],
)
def test_a_refusal_says_why_and_that_it_counts(refused, said):
    text = ui.denial(ImageResult("blocked", refused=refused))
    assert said in text
    assert "count as one of your pictures" in text


def test_a_picture_maker_that_says_no_asks_for_other_words():
    text = ui.denial(ImageResult("unavailable", refused="maker"))
    assert "Try other words" in text
    assert "count as one of your pictures" in text
    assert "temporarily unavailable" in ui.denial(ImageResult("unavailable"))


async def test_denial_does_not_send_attachment(monkeypatch):
    event = interaction()
    monkeypatch.setattr(ui.ai_gateway, "execute_image", AsyncMock(return_value=ImageResult("blocked")))
    await ui.submit_image(event, ImageProfile.QUICK, "library")
    response = event.edit_original_response.await_args.kwargs
    assert "safety" in response["content"]
    assert "attachments" not in response
    event.channel.send.assert_not_awaited()
    event.followup.send.assert_not_awaited()


async def test_panel_buttons_and_modal_gate(monkeypatch):
    view = AIPanelView()
    buttons = {child.custom_id for child in view.children}
    assert {"ai:image_quick", "ai:image_quality"} <= buttons
    event = interaction()
    monkeypatch.setattr(ui.ai_gateway, "image_guild_admitted", lambda *_: False)
    await ui.open_prompt(event, ImageProfile.QUICK)
    event.response.send_modal.assert_not_awaited()
    monkeypatch.setattr(ui.ai_gateway, "image_guild_admitted", lambda *_: True)
    await ui.open_prompt(event, ImageProfile.QUALITY)
    modal = event.response.send_modal.await_args.args[0]
    assert modal.profile is ImageProfile.QUALITY
    assert modal.prompt.max_length == 2048

async def test_delivery_failure_is_private_and_never_retries(monkeypatch):
    from core.runtime import usage
    events=[]
    monkeypatch.setattr(usage,"sink",events.append)
    event = interaction()
    event.channel.send.side_effect = discord.Forbidden(
        Mock(status=403, reason="Forbidden"), "Missing Permissions"
    )
    run = AsyncMock(return_value=ImageResult("success", GeneratedImage(b"pixels", "image/jpeg", "model"), 1234))
    monkeypatch.setattr(ui.ai_gateway, "execute_image", run)
    await ui.submit_image(event, ImageProfile.QUICK, "library")
    run.assert_awaited_once()
    event.channel.send.assert_awaited_once()
    event.followup.send.assert_not_awaited()
    assert "could not deliver" in event.edit_original_response.await_args.kwargs["content"]
    assert [(e.kind,e.outcome) for e in events]==[("delivery","error")]


async def test_non_messageable_channel_does_not_consume_quota(monkeypatch):
    event = interaction()
    event.channel = None
    run = AsyncMock()
    monkeypatch.setattr(ui.ai_gateway, "execute_image", run)
    await ui.submit_image(event, ImageProfile.QUICK, "library")
    run.assert_not_awaited()
    assert "messageable channel" in event.edit_original_response.await_args.kwargs["content"]


@pytest.mark.parametrize("name,shown", [
    ("rose", "rose"),
    ("**Rose**", r"\*\*Rose\*\* (`@rose`)"),
    ("@everyone", "@\u200beveryone (`@rose`)"),
    ("https://x.test", "https:\u200b//x.test (`@rose`)"),
    ("Admin (`@admin`)", r"Admin (\`@admin\`) (`@rose`)"),
])
def test_requester_is_plain_text_with_the_real_username(name, shown):
    assert ui._requester(SimpleNamespace(name="rose", display_name=name)) == shown


NO_FILES = discord.Permissions(send_messages=True)
NO_SEND = discord.Permissions(attach_files=True)


@pytest.mark.parametrize("member,bot,words", [
    (NO_FILES, MAY_POST, "You need permission"),
    (NO_SEND, MAY_POST, "You need permission"),
    (MAY_POST, NO_FILES, "I can't post"),
    (MAY_POST, NO_SEND, "I can't post"),
])
async def test_no_right_to_post_spends_nothing(monkeypatch, member, bot, words):
    run = AsyncMock()
    monkeypatch.setattr(ui.ai_gateway, "execute_image", run)
    monkeypatch.setattr(ui.ai_gateway, "image_guild_admitted", lambda *_: True)
    event = interaction(member, bot)
    await ui.submit_image(event, ImageProfile.QUICK, "library")
    assert words in event.edit_original_response.await_args.kwargs["content"]
    run.assert_not_awaited()
    event.channel.send.assert_not_awaited()
    event = interaction(member, bot)
    await ui.open_prompt(event, ImageProfile.QUICK)
    assert words in event.response.send_message.await_args.args[0]
    event.response.send_modal.assert_not_awaited()


def test_threads_have_their_own_right_and_administrators_have_all():
    thread = Mock(spec=discord.Thread)
    in_threads = discord.Permissions(send_messages_in_threads=True, attach_files=True)
    assert ui._can_post_images(in_threads, thread)
    assert not ui._can_post_images(MAY_POST, thread)
    assert ui._can_post_images(discord.Permissions(administrator=True), thread)


@pytest.mark.parametrize("status,words", [
    ("server_limit", "This server"), ("monthly_limit", "month"), ("member_limit", "your 4 pictures"),
])
async def test_limits_are_explained(monkeypatch, status, words):
    monkeypatch.setenv("AI_IMAGE_MEMBER_DAILY_IMAGES", "4")
    monkeypatch.setattr(ui.ai_gateway, "execute_image", AsyncMock(return_value=ImageResult(status)))
    event = interaction()
    await ui.submit_image(event, ImageProfile.QUICK, "library")
    assert words in event.edit_original_response.await_args.kwargs["content"]

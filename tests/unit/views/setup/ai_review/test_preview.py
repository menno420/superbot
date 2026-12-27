"""The screen before anything goes to an AI."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from services.guild_snapshot import ChannelMeta, GuildSnapshot
from services.setup_advisor_payload import Approved
from services.setup_plan import SetupPlanDraft
from views.setup.ai_review.main_panel import AIReviewPanelView
from views.setup.ai_review.preview import (
    CHANGED,
    NAMES_ONLY,
    NO_ANSWER,
    AskAIPreviewView,
    _NamesMenu,
)

_ASK = "services.setup_natural_language_advisor.suggest_from_approved"
_COLLECT = "views.setup.ai_review.preview.guild_snapshot.collect"


def snapshot(count=3, prefix="room"):
    return GuildSnapshot(
        guild_id=1,
        guild_name="Secret name",
        owner_id=3,
        channels=tuple(
            ChannelMeta(
                id=n,
                name=f"{prefix}-{n}",
                type="text",
                topic="t",
                parent_category=None,
                position=n,
                bot_can_view=True,
                bot_can_send=True,
                bot_can_embed=True,
                public=True,
            )
            for n in range(1, count + 1)
        ),
    )


def person(admin=True):
    member = MagicMock(spec=discord.Member)
    member.id = 7
    member.guild_permissions = SimpleNamespace(administrator=admin)
    return member


def press(member):
    interaction = MagicMock(spec=discord.Interaction)
    interaction.user = member
    channel = SimpleNamespace(
        name="room-1",
        category_id=None,
        is_nsfw=lambda: False,
        permissions_for=lambda _: SimpleNamespace(view_channel=True),
    )
    interaction.guild = SimpleNamespace(
        id=1,
        owner_id=3,
        unavailable=False,
        default_role=object(),
        get_member=lambda _: member,
        get_channel=lambda _: channel,
    )
    channel.guild = interaction.guild
    interaction.message = None
    interaction.response = MagicMock()
    interaction.response.is_done.return_value = False
    interaction.response.defer = AsyncMock(
        side_effect=lambda **_: interaction.response.is_done.configure_mock(
            return_value=True
        )
    )
    interaction.response.edit_message = AsyncMock()
    interaction.response.send_message = AsyncMock()
    interaction.edit_original_response = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


def view(selected=frozenset(), **more):
    return AskAIPreviewView(person(), snapshot=snapshot(**more), selected=selected)


def text(embed):
    return str(embed.to_dict())


@pytest.mark.asyncio
async def test_no_channel_is_named_until_it_is_picked():
    screen = view()
    assert "room-1" not in text(screen.render())
    assert "Nothing has been sent yet" in text(screen.render())
    interaction = press(screen._author)
    interaction.data = {"custom_id": screen._send.custom_id}
    [menu] = [item for item in screen.children if isinstance(item, _NamesMenu)]
    menu._values = ["2"]
    await menu.callback(interaction)
    shown = text(interaction.response.edit_message.await_args.kwargs["embed"])
    assert "room-2" in shown and "room-1" not in shown


@pytest.mark.asyncio
async def test_every_name_that_would_be_sent_is_on_the_screen():
    screen = view(
        count=90, prefix="a-rather-long-channel-name-that-goes-on-and-on-and-on"
    )
    await screen._all.callback(press(screen._author))
    embed = screen.render()
    rows = screen.preview.payload["channels"]
    assert len(rows) == 75 and screen.preview.payload["other_public_channels"] == 15
    assert embed.description.count("#a-rather-long") == 75
    assert len(embed.description) <= 4096 and len(embed) <= 6000
    assert len([i for i in screen.children if isinstance(i, _NamesMenu)]) == 3


@pytest.mark.asyncio
async def test_picking_in_one_menu_keeps_the_others():
    screen = view(selected=frozenset({1, 30}), count=40)
    second = [i for i in screen.children if isinstance(i, _NamesMenu)][1]
    second._values = ["31"]
    await second.callback(press(screen._author))
    assert screen.preview.selected == {1, 31}


@pytest.mark.asyncio
async def test_send_asks_with_what_was_shown():
    screen = view(selected=frozenset({1}))
    shown = screen.preview.payload
    interaction = press(screen._author)
    interaction.data = {"custom_id": screen._send.custom_id}
    ask = AsyncMock(return_value=SetupPlanDraft(source="openai", dropped=()))
    with patch(_COLLECT, AsyncMock(return_value=snapshot())), patch(_ASK, ask):
        await screen._send.callback(interaction)
        await screen._send.callback(press(screen._author))  # a second press
    ask.assert_awaited_once()
    [approved] = ask.await_args.args
    assert isinstance(approved, Approved)
    assert (approved.payload, approved.actor_id) == (shown, 7)
    opened = interaction.edit_original_response.await_args.kwargs["view"]
    assert isinstance(opened, AIReviewPanelView)


@pytest.mark.asyncio
async def test_a_changed_server_is_shown_and_not_sent():
    screen = view(selected=frozenset({1}))
    interaction = press(screen._author)
    interaction.data = {"custom_id": screen._send.custom_id}
    ask = AsyncMock()
    with (
        patch(_COLLECT, AsyncMock(return_value=snapshot(prefix="new"))),
        patch(_ASK, ask),
    ):
        await screen._send.callback(interaction)
    ask.assert_not_awaited()
    shown = text(interaction.edit_original_response.await_args.kwargs["embed"])
    assert CHANGED in shown and "new-1" in shown


@pytest.mark.asyncio
async def test_somebody_who_lost_their_rights_sends_nothing():
    screen = view()
    interaction = press(person(admin=False))
    ask = AsyncMock()
    with patch(_COLLECT, AsyncMock()), patch(_ASK, ask):
        await screen._send.callback(interaction)
    ask.assert_not_awaited()
    assert "Nothing was sent" in interaction.response.send_message.await_args.args[0]


@pytest.mark.asyncio
async def test_a_failure_says_so_and_can_be_tried_again():
    screen = view(selected=frozenset({1}))
    interaction = press(screen._author)
    interaction.data = {"custom_id": screen._send.custom_id}
    with (
        patch(_COLLECT, AsyncMock(return_value=snapshot())),
        patch(_ASK, AsyncMock(side_effect=RuntimeError)) as ask,
    ):
        await screen._send.callback(interaction)
        assert screen._send.custom_id != interaction.data["custom_id"]
        assert not screen.preview.named and screen._send.disabled
        await screen.show(press(screen._author), frozenset({1}))
        replay = press(screen._author)
        replay.data = interaction.data.copy()
        await screen._send.callback(replay)
        ask.assert_awaited_once()
    interaction.followup.send.assert_awaited_once()
    assert screen._done is False


@pytest.mark.asyncio
async def test_an_unusable_answer_is_not_presented_as_the_ai():
    screen = view(selected=frozenset({1}))
    interaction = press(screen._author)
    interaction.data = {"custom_id": screen._send.custom_id}
    with (
        patch(_COLLECT, AsyncMock(return_value=snapshot())),
        patch(_ASK, AsyncMock(return_value=SetupPlanDraft(source="deterministic"))),
    ):
        await screen._send.callback(interaction)
    assert interaction.edit_original_response.await_args.kwargs["content"] == NO_ANSWER


@pytest.mark.asyncio
async def test_without_ai_nothing_is_asked():
    screen = view(selected=frozenset({1}))
    interaction = press(screen._author)
    interaction.data = {"custom_id": screen._send.custom_id}
    ask = AsyncMock()
    with patch(_ASK, ask):
        await screen._without.callback(interaction)
    ask.assert_not_awaited()
    assert interaction.response.edit_message.await_args.kwargs["content"] == NAMES_ONLY


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["actor", "guild", "revision", "revoked", "hidden"])
async def test_changed_access_or_wrong_button_never_asks(change):
    screen = view(selected=frozenset({1}))
    interaction = press(screen._author)
    interaction.data = {"custom_id": screen._send.custom_id}
    if change == "actor":
        interaction.user = person()
        interaction.user.id = 42
    elif change == "guild":
        interaction.guild.id = 2
    elif change == "revision":
        await screen.show(press(screen._author), frozenset({1}))
    elif change == "revoked":
        interaction.guild.get_member = lambda _: None
    else:
        interaction.guild.get_channel(1).is_nsfw = lambda: True
    with (
        patch(_COLLECT, AsyncMock(return_value=snapshot())),
        patch(_ASK, AsyncMock()) as ask,
    ):
        await screen._send.callback(interaction)
    ask.assert_not_awaited()

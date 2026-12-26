"""The What's new page and the channel choice."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from services import whats_new_service as service
from utils.whats_new import News
from views import whats_new as page

ITEMS = tuple(
    News("2026-12-26", f"Item {n}", "fix", "Words.", n % 2 == 0) for n in range(12)
)


@pytest.fixture(autouse=True)
def _items():
    with patch.object(
        page, "news", lambda *, staff: ITEMS if staff else ITEMS[::2]
    ):
        yield


def _press(*, admin=True):
    member = MagicMock(spec=discord.Member, id=5)
    member.guild_permissions = discord.Permissions(administrator=admin)
    guild = MagicMock(id=1, owner_id=99)
    member.guild = guild
    interaction = MagicMock(user=member, guild=guild, guild_id=1)
    interaction.permissions = member.guild_permissions
    interaction.response.send_message = AsyncMock()
    interaction.response.edit_message = AsyncMock()
    interaction.response.defer = AsyncMock()
    interaction.response.is_done = MagicMock(return_value=False)
    interaction.original_response = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


def _labels(view):
    return [getattr(item, "label", None) for item in view.children]


async def test_members_page_through_their_news_without_the_channel_button():
    view = page.WhatsNewView(MagicMock(), staff=False)
    assert "Post news in a channel" not in _labels(view)
    assert view.pages == 2
    assert view._newer.disabled and not view._older.disabled
    assert not any("Item 1" == f.name[2:] for f in view.embed().fields)


async def test_admins_get_the_button_only_in_a_server():
    assert "Post news in a channel" in _labels(page.WhatsNewView(MagicMock(), staff=True))
    outside = page.WhatsNewView(MagicMock(), staff=True, in_server=False)
    assert "Post news in a channel" not in _labels(outside)


async def test_a_lost_right_stops_every_step():
    press = _press(admin=False)
    with patch.object(service, "save", AsyncMock()) as save:
        await page.show_choice(press)
        await page._save(press, "everyone", MagicMock())
        view = page.ChoiceView(press.user, service.Choice("off", None))
        await view._everyone.callback(press)
    save.assert_not_awaited()
    press.response.edit_message.assert_not_awaited()


async def test_a_channel_i_cannot_post_in_is_not_saved():
    press = _press()
    with (
        patch.object(service, "problem", return_value="I cannot post in #x."),
        patch.object(service, "save", AsyncMock()) as save,
    ):
        await page._save(press, "everyone", MagicMock())
    save.assert_not_awaited()
    assert "cannot post" in str(press.response.send_message.await_args)


@pytest.mark.parametrize(
    ("audience", "open_to_all", "words"),
    [
        ("everyone", True, None),
        ("everyone", False, "cannot see that channel"),
        ("staff", True, "Members can read that channel too"),
        ("staff", False, None),
    ],
)
async def test_saving_says_what_happens_next(audience, open_to_all, words):
    press = _press()
    channel = MagicMock(mention="#news", id=50)
    channel.permissions_for.return_value = SimpleNamespace(view_channel=open_to_all)
    with (
        patch.object(service, "problem", return_value=""),
        patch.object(service, "save", AsyncMock()) as save,
        patch.object(
            service, "choice", AsyncMock(return_value=service.Choice(audience, 50))
        ),
        patch.object(page.guild_resources, "resolve_channel", return_value=channel),
    ):
        await page._save(press, audience, channel)
    save.assert_awaited_once()
    embed = press.response.edit_message.await_args.kwargs["embed"]
    assert "nothing old is posted" in embed.description
    assert "✅" in embed.fields[0].name
    if words:
        assert words in embed.description
    else:
        assert "\n" not in embed.description


async def test_a_failed_save_is_not_called_saved():
    press = _press()
    with (
        patch.object(service, "problem", return_value=""),
        patch.object(service, "save", AsyncMock(side_effect=RuntimeError)),
        patch.object(service, "choice", AsyncMock(return_value=service.Choice("off", None))),
    ):
        await page._save(press, "off", None)
    embed = press.response.edit_message.await_args.kwargs["embed"]
    assert "could not save" in embed.description
    assert "Saved" not in embed.description


async def test_a_lost_channel_is_named_as_the_problem():
    guild = MagicMock()
    with patch.object(page.guild_resources, "resolve_channel", return_value=None):
        embed = page.choice_embed(guild, service.Choice("everyone", 50))
    assert "⛔" in embed.fields[0].name
    assert "gone" in embed.fields[0].value

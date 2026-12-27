"""The filters panel in Discord: the same answer as the bot, and who may change it."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services import message_filters
from services.automod_config import AutomodPolicy
from views.moderation import filters_panel
from views.moderation.filters_panel import FiltersPanel


def _state(**over):
    on = {"invites": True, "caps": True, "words": True}
    state = {
        "main": True,
        "filters": [
            {"key": f.key, "on": on.get(f.key, False), "action": "warn"}
            for f in message_filters.FILTERS
        ],
        "choices": [
            {"scope": "channel", "id": "5", "filters": {"invites": False}},
            {"scope": "category", "id": "9", "filters": {"spam": True}},
        ],
        "skipped": {"automod": ["6"], "image_moderation": []},
        "skip_staff": True,
        "words": [],
    }
    return {**state, **over}


def _channel(channel_id, name, category_id=None):
    channel = MagicMock(spec=discord.TextChannel, id=channel_id, category_id=category_id)
    channel.name, channel.mention = name, f"<#{channel_id}>"
    return channel


@pytest.fixture
def panel():
    category = MagicMock(
        spec=discord.CategoryChannel, id=9, mention="<#9>", category_id=None
    )
    category.name = "Games"
    channels = {
        5: _channel(5, "partners"),
        6: _channel(6, "rules"),
        7: _channel(7, "mine", 9),
        9: category,
    }
    guild = MagicMock(id=1, channels=list(channels.values()))
    guild.get_channel = channels.get
    author = SimpleNamespace(id=2)
    return FiltersPanel(author, guild, _state(), AutomodPolicy(enabled=True))


async def test_the_server_page_names_every_exception(panel):
    embed = panel.build_embed()
    assert "🟢 🔗 **Invite links** · removes and warns" in embed.description
    assert "the list is still empty" in embed.description
    different = embed.fields[0].value.splitlines()
    assert different[0] == "<#5> allowed: Invite links"
    assert different[1].startswith("<#6> allowed: Invite links, Spam")
    assert different[2] == "📁 Games filtered: Spam"


@pytest.mark.parametrize(
    ("place", "line"),
    [
        (5, "Allowed: chosen here"),
        (6, "Allowed: all message filters skip this channel"),
        (7, "Filtered, like the server"),
    ],
)
async def test_a_place_says_whose_choice_it_is(panel, place, line):
    panel.place = panel.guild.get_channel(place)
    lines = panel.build_embed().description.splitlines()
    assert lines[1] == f"-# {line}"


async def test_a_channel_follows_its_category(panel):
    panel.place = panel.guild.get_channel(7)
    assert "🟢 💬 **Spam**\n-# Filtered, from its category" in panel.build_embed().description


async def test_links_to_this_server_follow_the_invite_links(panel):
    panel.place = panel.guild.get_channel(5)  # invite links are allowed here
    assert "Links to this server**\n-# Allowed, because invite links are allowed here" in (
        panel.build_embed().description
    )
    panel.place = panel.guild.get_channel(7)
    panel.state["choices"].append({"scope": "channel", "id": "7", "filters": {"own_invites": False}})
    text = panel.build_embed().description
    assert "Invite links**\n-# Filtered, like the server" in text
    assert "Links to this server**\n-# Allowed: chosen here" in text


async def test_nothing_looks_on_while_the_main_switch_is_off(panel):
    panel.state["main"] = False
    for place in (None, panel.guild.get_channel(7)):
        panel.place = place
        text = panel.build_embed().description
        assert "⚫ 🔗 **Invite links**" in text and "off" in text


def _click(admin=True):
    interaction = MagicMock()
    interaction.user.guild_permissions = discord.Permissions(administrator=admin)
    interaction.user.id = 2
    interaction.response.send_message = AsyncMock()
    return interaction


def _button(panel, label):
    return next(
        b
        for b in panel.children
        if isinstance(b, discord.ui.Button) and str(b.label).endswith(label)
    )


@pytest.fixture
def saves(monkeypatch):
    choose = AsyncMock(return_value=({}, ""))
    monkeypatch.setattr(message_filters, "choose", choose)
    monkeypatch.setattr(
        message_filters, "server_state", AsyncMock(side_effect=lambda _g: _state())
    )
    monkeypatch.setattr(
        filters_panel.automod_config, "load_policy", AsyncMock(return_value=AutomodPolicy())
    )
    monkeypatch.setattr(filters_panel, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(filters_panel, "safe_edit", AsyncMock())
    return choose


async def test_a_press_changes_one_filter_in_one_place(panel, saves):
    panel.place, panel.picked = panel.guild.get_channel(5), "invites"
    panel._draw()
    assert _button(panel, "allow").disabled  # they are allowed here already
    await _button(panel, "same as server").callback(_click())
    assert saves.await_args.kwargs == {
        "scope_type": "channel",
        "scope_id": 5,
        "choices": {"invites": None},
    }


async def test_a_place_speaks_about_the_messages_and_the_server_about_the_filter(panel):
    """The owner pressed "On" for a channel because he thought that it allowed links."""

    def words():
        return [str(b.label) for b in panel.children if isinstance(b, filters_panel._ChooseButton)]

    panel.picked = "invites"
    panel._draw()
    assert words() == ["Invite links: on", "Invite links: off"]
    panel.place = panel.guild.get_channel(5)
    panel._draw()
    assert words() == ["Invite links: filter", "Invite links: allow", "Invite links: same as server"]


async def test_somebody_without_rights_changes_nothing(panel, saves):
    panel.place, panel.picked = panel.guild.get_channel(5), "invites"
    panel._draw()
    click = _click(admin=False)
    await _button(panel, "same as server").callback(click)
    saves.assert_not_awaited()
    assert "Only server admins" in click.response.send_message.await_args.args[0]


async def test_a_deleted_channel_is_said_not_saved(panel, saves):
    gone = _channel(77, "gone")
    panel.place, panel.picked = gone, "invites"
    panel._draw()
    await _button(panel, ": allow").callback(_click())
    saves.assert_not_awaited()
    assert "no longer there" in panel.build_embed().description


async def test_the_way_back_to_help_stays_after_a_press(panel, saves):
    back = discord.ui.Button(label="Back to Help", row=4)
    panel.add_item(back)
    panel.place, panel.picked = panel.guild.get_channel(5), "invites"
    for _ in range(3):
        await panel.refresh(_click())
        assert back in panel.children
        assert len(panel.children) == 7  # two lists, three choices, whole server, back


@pytest.mark.parametrize(("place", "label"), [(5, "server"), (7, "category"), (9, "server")])
async def test_the_way_back_names_what_it_goes_back_to(panel, place, label):
    panel.place = panel.guild.get_channel(place)
    panel._draw()
    assert _button(panel, f"Same as {label}")

"""Check my setup: saved, working and permitted are different things."""

from __future__ import annotations

import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from services import server_check
from services.automod_config import AutomodPolicy
from services.setup_essentials import ESSENTIALS, Essential, EssentialsStatus
from utils.check_card import render_check_card, render_places_card
from utils.ux_patterns.states import State
from views.setup.server_check import (
    ServerCheckView,
    check_embed,
    places_embed,
    rows_of,
    send_server_check,
)

ALL = frozenset(key for key, _ in ESSENTIALS)
SPAM_ON = AutomodPolicy(enabled=True, spam_enabled=True)


def _channel(guild, number, *, allowed=True, seen=True, category="Community"):
    channel = MagicMock(spec=discord.TextChannel, id=number, guild=guild)
    channel.mention = f"<#{number}>"
    channel.category = SimpleNamespace(name=category) if category else None

    def permissions(who):
        if who is guild.me:
            return discord.Permissions(view_channel=True, manage_messages=allowed)
        return discord.Permissions(view_channel=seen)

    channel.permissions_for.side_effect = permissions
    return channel


def _guild(permissions=None):
    guild = SimpleNamespace(id=1, owner_id=99, unavailable=False, text_channels=[])
    guild.me = SimpleNamespace(
        id=2,
        guild_permissions=discord.Permissions(
            moderate_members=True, kick_members=True, ban_members=True
        )
        if permissions is None
        else permissions,
    )
    return guild


def _viewer(guild):
    viewer = MagicMock(spec=discord.Member, id=99, guild=guild)
    viewer.guild_permissions = discord.Permissions.none()
    return viewer


async def _collect(guild, *, done=ALL, policy=SPAM_ON, limits=None):
    status = EssentialsStatus(
        tuple(Essential(key, label, key in done) for key, label in ESSENTIALS)
    )
    limits = limits or {}
    with (
        patch("services.setup_essentials.collect", AsyncMock(return_value=status)),
        patch("services.automod_config.load_policy", AsyncMock(return_value=policy)),
        patch("services.command_routing.get_filter_rules", AsyncMock(return_value={})),
        patch(
            "services.setup_review.limitation",
            AsyncMock(side_effect=lambda key, _guild: limits.get(key, "")),
        ),
    ):
        return await server_check.collect(guild, _viewer(guild))


def _text(embed):
    return "\n".join(
        [
            embed.title or "",
            embed.description or "",
            *(f"{f.name}\n{f.value}" for f in embed.fields),
            embed.footer.text or "",
        ]
    )


def _showcase():
    """28 channels, one of them with access: the server of 26 December."""
    guild = _guild()
    guild.text_channels = [_channel(guild, 100 + n, allowed=n == 0) for n in range(28)]
    return guild


@pytest.mark.asyncio
async def test_six_saved_and_one_channel_reads_as_one_thing_to_do():
    check = await _collect(_showcase())
    assert [row.value for row in rows_of(check)] == ["6 of 6", "5 of 6", "1 of 28"]
    text = _text(check_embed(check))
    assert text.startswith("⚠️ One thing needs you")
    assert "works in 1 of 28 channels" in text
    assert "%" not in text


@pytest.mark.asyncio
async def test_what_was_not_chosen_is_not_a_problem():
    check = await _collect(_guild(), done={"welcome"})
    assert check.attention == []
    text = _text(check_embed(check))
    assert "Everything you set up works" in text
    assert "only if you want it" in text
    assert "⛔" not in text and "⚠️" not in text


@pytest.mark.asyncio
async def test_nothing_set_up_is_a_beginning_not_an_error():
    text = _text(check_embed(await _collect(_guild(), done=set())))
    assert "Nothing is set up yet" in text
    assert "optional" in text


@pytest.mark.asyncio
async def test_saved_but_broken_says_why_and_comes_first():
    guild = _guild(discord.Permissions(kick_members=True))
    check = await _collect(guild, limits={"logging": "Choose a private staff channel."})
    assert [item.key for item in check.attention][0] == "moderation"
    text = _text(check_embed(check))
    assert "not allowed to time out or ban members" in text
    assert "Choose a private staff channel." in text


@pytest.mark.asyncio
async def test_a_failed_check_is_unknown_and_not_working():
    status = EssentialsStatus((Essential("welcome", "Greeting new members", True),))
    with (
        patch("services.setup_essentials.collect", AsyncMock(return_value=status)),
        patch("services.setup_review.limitation", AsyncMock(side_effect=RuntimeError)),
    ):
        check = await server_check.collect(_guild())
    assert check.items[0].state is State.UNKNOWN
    assert check.working == []


@pytest.mark.asyncio
async def test_channels_the_reader_cannot_see_are_counted_and_never_named():
    guild = _guild()
    guild.text_channels = [
        _channel(guild, 1),
        _channel(guild, 2, allowed=False),
        _channel(guild, 3, allowed=False, seen=False, category="Secret plans"),
        _channel(guild, 4),
    ]
    policy = AutomodPolicy(
        enabled=True, spam_enabled=True, exempt_channel_ids=frozenset({4})
    )
    check = await _collect(guild, policy=policy)
    places = check.coverage
    assert (places.works, places.blocked, places.exempt, places.hidden) == (1, 2, 1, 1)
    text = _text(places_embed(places))
    assert "<#3>" not in text and "Secret plans" not in text
    assert "1 counted that you cannot see" in text
    assert "Manage Messages" in text
    # What the picture gets is already filtered.
    assert [group.name for group in places.groups] == ["Community"]


@pytest.mark.asyncio
async def test_filter_off_or_without_rules():
    off = await _collect(_showcase(), policy=AutomodPolicy(enabled=False))
    assert off.coverage is None and len(rows_of(off)) == 2
    empty = await _collect(_showcase(), policy=AutomodPolicy(enabled=True))
    assert "no rule is chosen" in _text(check_embed(empty))


@pytest.mark.asyncio
async def test_the_card_and_its_words_say_the_same():
    view = ServerCheckView(_viewer(None), await _collect(_showcase()))
    with patch("views.setup.server_check.load_style", AsyncMock(return_value="plain")):
        embed, file = await view.screen(1)
    assert embed.image.url == "attachment://server-check.jpg"
    for number in ("6 of 6", "5 of 6", "1 of 28"):
        assert number in file.description
    # Without the picture the numbers are in the message itself.
    view.pictures = False
    embed, file = await view.screen(1)
    assert file is None
    assert "1 of 28" in _text(embed)


@pytest.mark.asyncio
async def test_a_failed_picture_leaves_the_text():
    view = ServerCheckView(_viewer(None), await _collect(_showcase()))
    with (
        patch("views.setup.server_check.load_style", AsyncMock(return_value="plain")),
        patch("views.setup.server_check.render_check_card", side_effect=RuntimeError),
    ):
        embed, file = await view.screen(1)
    assert file is None
    assert "1 of 28" in _text(embed)


@pytest.mark.asyncio
async def test_the_main_button_goes_to_the_problem():
    view = ServerCheckView(_viewer(None), await _collect(_showcase()))
    labels = [item.label for item in view.children]
    assert labels == ["Fix: Spam filter", "Check again", "Text only"]
    fine = _guild()
    fine.text_channels = [_channel(fine, 1)]
    view = ServerCheckView(_viewer(None), await _collect(fine))
    assert [i.label for i in view.children] == [
        "Show channels",
        "Check again",
        "Text only",
    ]


@pytest.mark.asyncio
async def test_rights_are_read_again_at_every_press():
    guild = _showcase()
    view = ServerCheckView(_viewer(guild), await _collect(guild))
    interaction = MagicMock(guild=guild, guild_id=1, user=_viewer(guild))
    interaction.user.id = 5  # not the owner any more
    interaction.response.defer = AsyncMock()
    interaction.response.is_done = MagicMock(return_value=True)
    interaction.followup.send = AsyncMock()
    interaction.edit_original_response = AsyncMock()
    with (
        patch("services.setup_session.resume_session", AsyncMock(return_value=None)),
        patch("views.setup.server_check.collect", AsyncMock()) as collect,
    ):
        await view._once_more.callback(interaction)
        assert not await send_server_check(interaction)
    collect.assert_not_awaited()
    interaction.edit_original_response.assert_not_awaited()
    assert "may set up" in str(interaction.followup.send.await_args)


def test_cards_draw_on_every_size():
    from PIL import Image

    from utils.check_card import Row

    none = Row("Set up", "0 of 6", ((0, State.WORKING), (6, State.OFF)))
    one = Row("Channels", "1 of 500", ((1, State.WORKING), (499, State.BLOCKED)))
    empty = Row("Empty", "0 of 0", ())
    data = render_check_card("Server check", [none, one, empty], "plain")
    assert Image.open(io.BytesIO(data)).width == 860
    many = [(f"Category {n}", n, 60 - n) for n in range(12)]
    assert render_places_card("Where?", many, "plain")
    assert render_places_card("Where?", [], "plain")


@pytest.mark.asyncio
async def test_a_missing_permission_explains_discord_instead_of_opening_settings():
    """Seen live: the button opened settings that could not solve it."""
    guild = _guild(discord.Permissions.none())
    check = await _collect(guild, done={"moderation"})
    first = check.attention[0]
    assert first.note == (
        "I am not allowed to time out, kick or ban members in this server."
    )
    view = ServerCheckView(_viewer(guild), check)
    interaction = MagicMock()
    interaction.response.send_message = AsyncMock()
    with patch("views.settings.destinations.open_destination", AsyncMock()) as opened:
        await view._fix.callback(interaction)
    opened.assert_not_awaited()
    text = _text(interaction.response.send_message.await_args.kwargs["embed"])
    for name in ("Timeout Members", "Kick Members", "Ban Members"):
        assert name in text
    assert interaction.response.send_message.await_args.kwargs["ephemeral"]


def test_every_category_is_in_the_picture():
    from utils import check_card

    drawn = []

    class Canvas:
        draw = MagicMock(textlength=lambda *_a, **_k: 10)

        def text(self, _xy, words, **_):
            drawn.append(words)

        def panel(self, *_a, **_k): ...
        def font(self, *_a, **_k): ...
        def to_jpeg(self, **_):
            return b"x"

    places = [(f"C{n}", 1, 2) for n in range(12)]
    with (
        patch.object(check_card, "open_canvas", return_value=Canvas()),
        patch.object(check_card, "shade"),
    ):
        check_card.render_places_card("Where?", places, "plain")
    assert "4 more" in drawn
    totals = [int(t.split(" of ")[1]) for t in drawn if " of " in t]
    assert sum(totals) == 36

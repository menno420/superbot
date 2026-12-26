"""The guide page: private, by the reader's rights of this moment."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from services import guides, task_finder
from services.help_projection import HelpProjection
from views import guide as page


def _pages(*titles, opens=""):
    return [guides.Page(t, "📖", f"About {t}", "Open it", opens) for t in titles]


def _press():
    interaction = MagicMock(user=MagicMock(id=5), guild_id=1)
    interaction.response.is_done = MagicMock(return_value=False)
    interaction.response.defer = AsyncMock()
    interaction.response.send_message = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


@pytest.fixture
def world():
    """A reader whose rights and pages a test can change between presses."""
    state = SimpleNamespace(
        staff=True,
        pages={
            guides.MEMBER: _pages("One", "Two", "Three"),
            guides.STAFF: _pages("Setup", opens="hub:settings"),
            guides.HANDY: _pages("Everyday"),
        },
    )

    async def reader(_interaction):
        return SimpleNamespace(staff=state.staff, may_open=lambda _to: state.staff)

    async def pages(which, _reader):
        return state.pages[which]

    with (
        patch.object(guides.Reader, "of", reader),
        patch.object(guides, "pages", pages),
    ):
        yield state


def _labels(view):
    return [i.label for i in view.children if isinstance(i, discord.ui.Button)]


async def test_a_page_says_where_you_are_and_what_is_next(world):
    embed, view = await page.build_guide(_press(), title="Two")
    assert "Two" in embed.title
    assert embed.footer.text == "Guide for members · 2 of 3"
    turns = [i for i in view.children if isinstance(i, page._Turn)]
    assert [t.title for t in turns] == ["One", "Three"]


async def test_a_member_is_not_offered_the_staff_guide_even_by_name(world):
    world.staff = False
    embed, view = await page.build_guide(_press(), guides.STAFF)
    assert view.which == guides.MEMBER
    assert "For staff" not in _labels(view)


async def test_lost_rights_count_at_the_next_press(world):
    _, view = await page.build_guide(_press(), guides.STAFF)
    world.staff = False
    with patch.object(page, "safe_edit", AsyncMock()) as edit:
        await view.go(_press(), guides.STAFF, title="Setup")
    assert edit.await_args.kwargs["view"].which == guides.MEMBER

    press = _press()
    button = next(i for i in view.children if isinstance(i, page._Open))
    with (
        patch("views.settings.destinations.open_destination", AsyncMock()) as opened,
        patch.object(page, "safe_followup", AsyncMock()) as said,
    ):
        await button.callback(press)
    assert "not available" in said.await_args.args[1]
    opened.assert_not_awaited()


async def test_a_page_that_has_gone_falls_back_to_the_first(world):
    embed, _ = await page.build_guide(_press(), title="Gone")
    assert "One" in embed.title


async def test_nothing_to_show_is_said(world):
    world.pages[guides.HANDY] = []
    embed, view = await page.build_guide(_press(), guides.HANDY)
    assert "nothing to show" in embed.description
    assert _labels(view) == ["For members", "For staff"]


async def test_outside_a_server_it_says_where_to_go(world):
    press = _press()
    press.guild = None
    with patch.object(page, "safe_followup", AsyncMock()) as said:
        await page.open_guide(press)
    assert "inside a server" in said.await_args.args[1]
    assert said.await_args.kwargs["ephemeral"] is True


async def test_a_feature_that_is_off_is_not_in_the_guide():
    bot = MagicMock()
    command = SimpleNamespace(
        qualified_name="games", checks=[], parent=None, root_parent=None
    )
    bot.get_command = {"games": command}.get
    reader = guides.Reader(
        bot, MagicMock(), None, "user", HelpProjection.registry_defaults("user")
    )
    refusal = AsyncMock(return_value=None)
    with patch.object(guides.command_routing, "command_refusal", refusal):
        assert await reader.may("!games now")
        assert not await reader.may("!gone")
        reader._known.clear()
        refusal.return_value = "Games are off in this server."
        assert not await reader.may("!games now")
    assert refusal.await_args.kwargs == {"everywhere": True}


@pytest.mark.parametrize(
    ("words", "to"),
    [
        ("guide", "member:guide"),
        ("handleiding", "member:guide"),
        ("how does the bot work", "member:guide"),
        ("hoe werkt de bot", "member:guide"),
        ("getting started", "member:guide"),
        ("guide for admins", "member:guide.staff"),
        ("admin guide", "member:guide.staff"),
        ("handleiding voor beheerders", "member:guide.staff"),
        ("cheat sheet", "member:guide.handy"),
        ("cheatsheet", "member:guide.handy"),
        ("useful commands", "member:guide.handy"),
        ("handige commando's", "member:guide.handy"),
        ("hidden commands", "member:guide.handy"),
    ],
)
def test_help_finds_them_in_both_languages(words, to):
    found = task_finder.find(words)
    assert found and found[0].destination == to

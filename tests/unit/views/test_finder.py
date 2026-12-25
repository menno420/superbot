"""The finder panel: who sees what, one click to the panel, and a way back."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from cogs.help_cog import HelpCategoryView, HelpCog
from services.help_projection import HelpProjection
from services.task_finder import Entry
from views import finder
from views.roles import role_places
from views.settings import destinations

ADMIN_THING = Entry("Block words", "config:blocked_words", "cleanup")
MEMBER_THING = Entry("Play a game", "panel:games", "games")


def _interaction(*, admin: bool = False) -> MagicMock:
    i = MagicMock(spec=discord.Interaction)
    i.user = SimpleNamespace(
        id=5, guild_permissions=discord.Permissions(administrator=admin)
    )
    i.guild, i.guild_id = SimpleNamespace(id=1), 1
    state = {"done": False}

    def _ack(*_a, **_k):
        state["done"] = True

    i.response = MagicMock()
    i.response.is_done = MagicMock(side_effect=lambda: state["done"])
    for name in ("defer", "send_message", "edit_message", "send_modal"):
        setattr(i.response, name, AsyncMock(side_effect=_ack))
    i.followup = MagicMock(send=AsyncMock(), edit_message=AsyncMock())
    i.message = MagicMock()
    return i


def _seen_as(tier: str):
    return patch(
        "services.help_projection.project_help",
        new=AsyncMock(return_value=HelpProjection.registry_defaults(tier)),
    )


def _button(view, label: str):
    return next(c for c in view.children if getattr(c, "label", None) == label)


@pytest.mark.asyncio
async def test_a_member_is_never_offered_admin_panels():
    with _seen_as("user"), patch(
        "services.governance_service.GovernanceContext.from_interaction"
    ):
        for words in ("block a word", "role when someone joins", "deleted messages"):
            for entry in await finder.find_for(_interaction(), words):
                assert not destinations.needs_admin(entry.destination)


@pytest.mark.asyncio
async def test_an_admin_is_offered_them():
    with _seen_as("administrator"), patch(
        "services.governance_service.GovernanceContext.from_interaction"
    ):
        found = await finder.find_for(_interaction(admin=True), "block a word")
    assert found[0].destination == "config:blocked_words"


@pytest.mark.asyncio
async def test_a_result_opens_in_place_with_a_way_back():
    view = finder.FindResultsView(MagicMock(id=5), "game", [MEMBER_THING])
    i = _interaction()
    page = (discord.Embed(title="Games"), discord.ui.View())
    with patch.object(finder, "open_destination", AsyncMock(return_value=page)):
        await _button(view, "Play a game").callback(i)
    shown = i.followup.edit_message.await_args.kwargs
    assert shown["embed"].title == "Games"
    assert _button(shown["view"], "◀ Back to results")


@pytest.mark.asyncio
async def test_a_result_opened_after_losing_admin_is_refused():
    """The list was drawn for an admin; the click comes from someone who is not."""
    view = finder.FindResultsView(MagicMock(id=5), "block", [ADMIN_THING])
    i = _interaction(admin=False)
    await _button(view, "Block words").callback(i)
    assert "admins" in i.followup.send.await_args.kwargs["content"]
    i.followup.edit_message.assert_not_awaited()


def test_results_show_no_raw_names_and_no_pings():
    embed = finder.build_results_embed("**x** `y`", [ADMIN_THING, MEMBER_THING])
    assert "config:" not in embed.description and "**x**" not in embed.title
    assert "Nothing found" in finder.build_results_embed("zz", []).title


@pytest.mark.asyncio
async def test_help_home_and_settings_home_both_offer_the_search():
    from views.settings.hub import SettingsHubView

    for view in (
        HelpCategoryView(member_tier="user"),
        SettingsHubView(MagicMock(id=5)),
    ):
        i = _interaction()
        await _button(view, finder.FIND_LABEL).callback(i)
        assert isinstance(i.response.send_modal.await_args.args[0], finder.FindModal)


@pytest.mark.asyncio
async def test_help_with_plain_words_answers_with_results():
    """``!help block a word`` said "No command or category found"."""
    ctx = MagicMock(send=AsyncMock(), prefix="!")
    bot = MagicMock(get_command=MagicMock(return_value=None))
    with (
        patch("cogs.help_cog._resolve_projection", new=AsyncMock()),
        patch("cogs.help_cog.GovernanceContext.from_ctx"),
        patch.object(finder, "find_for", AsyncMock(return_value=[ADMIN_THING])),
    ):
        await HelpCog.help_command.callback(HelpCog(bot), ctx, category="block a word")
    sent = ctx.send.await_args.kwargs
    assert "Block words" in sent["embed"].description
    assert _button(sent["view"], "Block words")


# --- choose my roles ---------------------------------------------------------


@pytest.mark.asyncio
async def test_role_places_lists_only_menus_the_member_can_see():
    member = MagicMock(spec=discord.Member, id=5)
    seen, hidden = MagicMock(), MagicMock()
    seen.permissions_for.return_value = discord.Permissions.all()
    hidden.permissions_for.return_value = discord.Permissions.none()
    i = _interaction()
    i.user = member
    i.guild = SimpleNamespace(id=1, get_channel={10: seen, 11: hidden}.get)
    menus = [
        {"channel_id": 10, "message_id": 100, "title": "Colours"},
        {"channel_id": 11, "message_id": 101, "title": "Secret"},
        {"channel_id": 10, "message_id": None, "title": "Not posted"},
        {"channel_id": 12, "message_id": 102, "title": "Channel gone"},
    ]
    with patch.object(
        role_places.reaction_role_service, "list_menus", AsyncMock(return_value=menus)
    ):
        embed, _ = await role_places.build_role_places(i)
    assert "channels/1/10/100" in embed.description
    for absent in ("Secret", "Not posted", "Channel gone"):
        assert absent not in embed.description


@pytest.mark.asyncio
@pytest.mark.parametrize("tier", ["user", "moderator"])
@pytest.mark.parametrize("query", ["block a word", "role when someone joins"])
async def test_unavailable_tasks_do_not_suggest_unrelated_games(tier, query):
    with _seen_as(tier), patch(
        "services.governance_service.GovernanceContext.from_interaction"
    ):
        assert await finder.find_for(_interaction(), query) == []
    message = finder.build_results_embed(query, []).description
    assert "Search again" in message and "/help" in message

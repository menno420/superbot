"""Starting a giveaway from the panel: the same checks as ``/giveaway start``."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services.giveaway_service import GiveawayError
from services.settings_mutation import (
    SettingsMutationPipeline,
    UnauthorizedSettingsMutationError,
)
from views import giveaway_builder
from views.giveaway_builder import GiveawayListView, GiveawayModal


def _interaction(*, allowed: bool = True) -> MagicMock:
    i = MagicMock()
    i.user = SimpleNamespace(
        id=5, guild_permissions=discord.Permissions(manage_channels=allowed)
    )
    i.channel = MagicMock(spec=discord.TextChannel)
    i.response.is_done = MagicMock(return_value=False)
    i.response.defer = AsyncMock(
        side_effect=lambda **_k: setattr(i.response.is_done, "return_value", True)
    )
    i.response.send_message = AsyncMock()
    i.followup.send = AsyncMock()
    return i


def _modal(winners: str = "2", start=None) -> GiveawayModal:
    modal = GiveawayModal(SimpleNamespace(_start_giveaway=start or AsyncMock()))
    modal.prize._value, modal.duration._value = "A game", "1d"
    modal.winners._value = winners
    return modal


@pytest.fixture(autouse=True)
def no_earlier_rules(monkeypatch):
    monkeypatch.setattr(
        giveaway_builder.giveaway_service, "latest_rules", AsyncMock(return_value=None)
    )


@pytest.mark.asyncio
async def test_the_form_opens_a_private_preview_and_posts_nothing():
    start = AsyncMock()
    i = _interaction()
    await _modal(start=start).on_submit(i)
    start.assert_not_awaited()
    sent = i.followup.send.await_args.kwargs
    assert sent["ephemeral"] is True
    assert "A game" in sent["embed"].description
    assert isinstance(sent["view"], giveaway_builder.BuilderView)


@pytest.mark.asyncio
@pytest.mark.parametrize("winners", ["0", "-1", "many", "999", ""])
async def test_a_bad_winner_count_starts_nothing(winners):
    start = AsyncMock()
    i = _interaction()
    await _modal(winners, start).on_submit(i)
    start.assert_not_awaited()
    i.response.send_message.assert_awaited_once()


@pytest.mark.asyncio
async def test_permission_is_read_again_when_the_form_is_sent():
    start = AsyncMock()
    await _modal(start=start).on_submit(_interaction(allowed=False))
    start.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_refusal_is_shown_and_the_page_stays():
    i = _interaction()
    i.edit_original_response = AsyncMock()
    await _modal(start=AsyncMock(side_effect=GiveawayError("off here"))).on_submit(i)
    page = i.followup.send.await_args.kwargs["view"]
    i.response.is_done.return_value = False
    await page.post.callback(i)
    assert "off here" in i.followup.send.await_args.kwargs["content"]
    i.edit_original_response.assert_not_awaited()


def _list(*, enabled):
    fresh = (discord.Embed(title="fresh"), SimpleNamespace(message=None))
    cog = SimpleNamespace(_giveaway_list=AsyncMock(return_value=fresh))
    return GiveawayListView(SimpleNamespace(id=5), cog, enabled=enabled)


def _labels(view):
    return [getattr(c, "label", None) for c in view.children]


def test_the_list_offers_only_the_button_that_works_now():
    assert _labels(_list(enabled=True)) == ["Start a giveaway"]
    assert _labels(_list(enabled=False)) == ["Turn giveaways on"]


@pytest.mark.asyncio
@pytest.mark.parametrize("allowed", [True, False])
async def test_turning_giveaways_on_goes_through_the_checked_save(monkeypatch, allowed):
    save = AsyncMock(side_effect=None if allowed else UnauthorizedSettingsMutationError)
    monkeypatch.setattr(SettingsMutationPipeline, "set_value", save)
    view, i = _list(enabled=False), _interaction()
    i.followup.edit_message = AsyncMock()
    await view.turn_on.callback(i)
    assert save.await_args.args[1:4] == ("proof_channel", "giveaways_enabled", True)
    assert view.cog._giveaway_list.await_count == int(allowed)
    assert i.followup.edit_message.await_count == int(allowed)
    if not allowed:
        assert "Only server admins" in i.followup.send.await_args.kwargs["content"]

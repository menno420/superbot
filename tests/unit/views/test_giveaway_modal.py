"""Starting a giveaway from the panel: the same checks as ``/giveaway start``."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services.giveaway_service import GiveawayError
from views.proof_channel import GiveawayModal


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


@pytest.mark.asyncio
async def test_it_starts_through_the_one_start_path():
    start = AsyncMock(return_value="started")
    i = _interaction()
    await _modal(start=start).on_submit(i)
    assert start.await_args.kwargs == {
        "prize": "A game", "duration_text": "1d", "winners": 2, "required_role": None,
    }
    assert i.followup.send.await_args.kwargs["content"] == "started"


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
async def test_a_refusal_is_shown():
    i = _interaction()
    await _modal(start=AsyncMock(side_effect=GiveawayError("off here"))).on_submit(i)
    assert "off here" in i.followup.send.await_args.kwargs["content"]

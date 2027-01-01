"""The lasting adventure panel: ids that survive restarts and private answers."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from views.adventure import board, presses
from views.adventure.menu import AdventureHomeView


def _staff(is_staff: bool):
    member = MagicMock(spec=discord.Member)
    member.id = 7
    member.guild_permissions = discord.Permissions(manage_channels=is_staff)
    member.guild = SimpleNamespace(owner_id=1)
    return member


def test_panel_buttons_are_ids_the_router_can_read():
    ids = [item.custom_id for item in board.board_buttons().children]
    assert ids == [
        "adventure:board:start",
        "adventure:board:join",
        "adventure:board:mine",
        "adventure:board:how",
    ]


def test_panel_texts_fit_one_embed():
    for embed in (board.board_embed(), board.how_embed(), board.parties_embed([])):
        assert 0 < len(embed.description) <= 4096
    assert "Start a story" in board.parties_embed([]).description


def test_a_waiting_party_is_listed_with_its_link():
    game = SimpleNamespace(
        story=SimpleNamespace(emoji="🏛️", title="The City"),
        guild_id=1,
        channel_id=2,
        lobby_id=3,
        host_id=4,
        party=[object()],
    )
    text = board.parties_embed([game]).description
    assert "https://discord.com/channels/1/2/3" in text
    assert "1/4" in text


@pytest.mark.asyncio
@pytest.mark.parametrize("is_staff", [True, False])
async def test_only_staff_are_offered_the_panel(is_staff):
    labels = [
        getattr(item, "label", None)
        for item in AdventureHomeView(_staff(is_staff)).children
    ]
    assert ("Post a start panel here" in labels) is is_staff


@pytest.mark.asyncio
async def test_a_panel_press_needs_no_adventure(monkeypatch):
    handled = AsyncMock()
    monkeypatch.setattr(presses, "board_press", handled)
    interaction = object()
    await presses.handle_press(MagicMock(), interaction, "board:join")
    handled.assert_awaited_once_with(interaction, "join")

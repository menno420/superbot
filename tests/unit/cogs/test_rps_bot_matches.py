"""Matches against the bot: one per channel, and each of them ends."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from cogs.rps_tournament import _bot_matches as module


@pytest.fixture
def rooms(monkeypatch):
    made: list[MagicMock] = []

    async def room(_guild, _player):
        made.append(MagicMock(id=len(made) + 1, send=AsyncMock()))
        return made[-1]

    monkeypatch.setattr(module, "create_bot_match_channel", room)
    monkeypatch.setattr(module, "delete_later", AsyncMock())
    monkeypatch.setattr(module, "update_player_stats", MagicMock())
    monkeypatch.setattr(module.random, "choice", lambda _: "scissors")
    module.reset_state()
    yield made
    module.reset_state()


def _member(number: int, admin: bool = False) -> MagicMock:
    member = MagicMock(spec=discord.Member, id=number, bot=False)
    member.display_name = member.mention = f"P{number}"
    member.guild_permissions = SimpleNamespace(administrator=admin)
    return member


def _ctx(author, guild_id: int = 1) -> MagicMock:
    ctx = MagicMock(author=author, send=AsyncMock())
    ctx.guild.id = guild_id
    return ctx


async def _start(ctx, *others, best_of=1):
    await module.run_rps_bot_command(ctx, "classic", 3, None, best_of, others)


async def test_a_win_returns_at_once(rooms):
    player = _member(1)
    await _start(_ctx(player))
    message = MagicMock(author=player, content="rock", channel=rooms[0])
    await asyncio.wait_for(module.handle_bot_match_move(message), 1)
    assert not module.channel_is_bot_match(rooms[0].id)
    assert "wins the match" in rooms[0].send.await_args.args[0]


async def test_the_same_member_in_two_servers(rooms):
    player = _member(1)
    await _start(_ctx(player, 1))
    await _start(_ctx(player, 2))
    assert len(rooms) == 2 and all(module.channel_is_bot_match(r.id) for r in rooms)
    again = _ctx(player, 1)
    await _start(again)
    assert len(rooms) == 2
    assert "already playing" in again.send.await_args.args[0]


async def test_only_an_admin_starts_one_for_others(rooms):
    ctx = _ctx(_member(1))
    await _start(ctx, _member(2))
    assert rooms == []
    await _start(_ctx(_member(1, admin=True)), _member(2))
    assert len(rooms) == 1


async def test_a_match_nobody_plays_ends(rooms, monkeypatch):
    monkeypatch.setattr(module, "IDLE_SECONDS", 0.02)
    await _start(_ctx(_member(1)))
    await asyncio.sleep(0.1)
    assert not module.channel_is_bot_match(rooms[0].id)

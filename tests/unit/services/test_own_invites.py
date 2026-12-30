"""Which invite links count as links to the server itself."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services import own_invites


@pytest.fixture
def bot():
    own_invites.reset_for_tests()

    async def fetch(code, **_kwargs):
        if code == "gone":
            raise discord.NotFound(MagicMock(status=404), "unknown invite")
        if code == "broken":
            raise RuntimeError("no answer")
        if code == "group":
            return SimpleNamespace(guild=None)
        return SimpleNamespace(guild=SimpleNamespace(id=1 if code.startswith("home") else 2))

    return SimpleNamespace(fetch_invite=AsyncMock(side_effect=fetch))


@pytest.mark.parametrize(
    ("text", "own"),
    [
        ("discord.gg/home", True),
        ("Join us: https://discord.gg/home!", True),
        ("[here](https://discord.com/invite/home)", True),
        ("https://discord.gg/home?event=5", True),
        ("discord.gg/home and discordapp.com/invite/home2", True),
        ("no link at all", False),
        ("discord.gg/away", False),
        ("discord.gg/home discord.gg/away", False),
        ("[discord.gg/home](https://discord.gg/away)", False),
        ("discord.gg/home,discord.gg/away", False),
        ("discord.gg/gone", False),
        ("discord.gg/broken", False),
        ("discord.gg/group", False),
        # Not quite the code: Discord may open something else.
        ("discord.gg/home%2Faway", False),
        ("discord.gg/home/away", False),
        ("discord.gg/home discord.gg/%61way", False),
        ("discord.gg/home1 discord.gg/home2 discord.gg/home3 discord.gg/home4", False),
    ],
)
async def test_every_link_has_to_lead_here(bot, text, own):
    assert await own_invites.only_to_this_server(bot, 1, text) is own


async def test_an_answer_is_remembered_but_a_failure_is_not(bot):
    for code in ("home", "home", "broken", "broken"):
        await own_invites.only_to_this_server(bot, 1, f"discord.gg/{code}")
    assert [c.args[0] for c in bot.fetch_invite.await_args_list] == ["home", "broken", "broken"]


async def test_discord_that_does_not_answer_does_not_hold_the_message(bot, monkeypatch):
    monkeypatch.setattr(own_invites, "WAIT_SECONDS", 0.01)
    cancelled = asyncio.Event()

    async def stalled(*_args, **_kwargs):
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise

    bot.fetch_invite = AsyncMock(side_effect=stalled)
    assert not await own_invites.only_to_this_server(bot, 1, "discord.gg/home")
    bot.fetch_invite.assert_awaited_once_with("home", with_counts=False)
    assert cancelled.is_set()

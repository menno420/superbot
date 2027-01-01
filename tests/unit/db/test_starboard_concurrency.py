"""Two stars arriving together must put one post on the board (real database)."""

import asyncio
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from cogs import starboard_cog
from utils import db
from utils.db import pool

pytestmark = pytest.mark.skipif(
    not os.environ.get("REQUIRE_POSTGRES"),
    reason="REQUIRE_POSTGRES unset — real-Postgres test",
)

GUILD, SOURCE, BOARD, MESSAGE = 1398000000000990061, 62, 63, 64


async def _clear():
    for name in ("starboard_entries", "starboard_settings"):
        await pool.execute(f"DELETE FROM {name} WHERE guild_id = $1", (GUILD,))  # noqa: S608


async def test_simultaneous_stars_post_once(monkeypatch):
    message = MagicMock(spec=discord.Message)
    message.id = MESSAGE
    message.reactions = [SimpleNamespace(emoji="⭐", count=3)]
    source = MagicMock(spec=discord.TextChannel)

    async def fetch(_id):
        await asyncio.sleep(0.01)
        return message

    source.fetch_message = fetch
    message.channel = source
    board = MagicMock(spec=discord.TextChannel)

    sends: list[dict] = []

    async def send(**kwargs):
        sends.append(kwargs)
        await asyncio.sleep(0.05)
        return SimpleNamespace(id=900 + len(sends))

    board.send = send
    existing = MagicMock()
    existing.edit = AsyncMock()
    board.fetch_message = AsyncMock(return_value=existing)
    guild = SimpleNamespace(id=GUILD)
    bot = SimpleNamespace(
        user=None,
        get_guild=lambda _i: guild,
        get_channel={SOURCE: source, BOARD: board}.get,
    )
    monkeypatch.setattr(starboard_cog, "content_may_flow", lambda _s, _d: True)
    monkeypatch.setattr(starboard_cog, "_build_embed", lambda *_a: discord.Embed())
    monkeypatch.setattr(starboard_cog, "_header", lambda *_a: "⭐")
    payload = SimpleNamespace(
        guild_id=GUILD, user_id=1, channel_id=SOURCE, message_id=MESSAGE, emoji="⭐"
    )
    await db.init()
    try:
        await _clear()
        from utils.db import starboard as table

        await table.set_settings(GUILD, channel_id=BOARD, threshold=3, emoji="⭐")
        await table.set_self_star(GUILD, True)
        cog = starboard_cog.StarboardCog(bot)
        await asyncio.gather(cog._handle(payload), cog._handle(payload))
        assert len(sends) == 1
    finally:
        await _clear()
        await db.close()

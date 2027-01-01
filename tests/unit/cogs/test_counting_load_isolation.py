"""One unreadable guild must not stop counting elsewhere, or erase saved games.

Saving writes a guild's whole counting state, so anything that starts a game
on a guild whose state was never read would overwrite the saved games.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

import cogs.counting_cog as counting_cog
from cogs.counting._channel_manager import enable_channel
from cogs.counting._stage import CountingStage
from cogs.counting._state import ensure_loaded, load_all
from cogs.counting_cog import CountingCog

_SAVED = {"channels": {"5": {"current_count": 41, "mode": "normal"}}}


def _cog(monkeypatch, reads) -> CountingCog:
    bot = MagicMock()
    bot.wait_until_ready = AsyncMock()
    bot.guilds = [MagicMock(id=1), MagicMock(id=2)]
    monkeypatch.setattr(counting_cog.db, "get_counting_state", reads)
    return CountingCog(bot)


@pytest.mark.asyncio
async def test_one_failed_read_does_not_stop_the_other_guilds(monkeypatch):
    async def reads(guild_id):
        if guild_id == 1:
            raise RuntimeError("db hiccup")
        return dict(_SAVED)

    cog = _cog(monkeypatch, reads)
    await load_all(cog)

    assert cog.count_data["2"] == _SAVED
    assert "1" not in cog.count_data  # unknown, not "no games"


@pytest.mark.asyncio
async def test_enabling_on_an_unread_guild_keeps_the_saved_games(monkeypatch):
    cog = _cog(monkeypatch, AsyncMock(return_value={"channels": {"5": {}}}))
    monkeypatch.setattr(counting_cog.db, "set_counting_state", AsyncMock())

    assert await enable_channel(cog, "1", "9", "normal")

    assert set(cog.count_data["1"]["channels"]) == {"5", "9"}


@pytest.mark.asyncio
async def test_failed_read_refuses_the_change(monkeypatch):
    cog = _cog(monkeypatch, AsyncMock(side_effect=RuntimeError("db down")))
    write = AsyncMock()
    monkeypatch.setattr(counting_cog.db, "set_counting_state", write)

    with pytest.raises(RuntimeError):
        await enable_channel(cog, "1", "9", "normal")

    assert cog.count_data == {}
    write.assert_not_awaited()


@pytest.mark.asyncio
async def test_late_boot_load_does_not_undo_a_change(monkeypatch):
    cog = _cog(monkeypatch, AsyncMock(return_value={}))
    cog.count_data["1"] = {"channels": {"9": {}}}

    await load_all(cog)

    assert cog.count_data["1"] == {"channels": {"9": {}}}


@pytest.mark.asyncio
async def test_first_move_after_a_failed_boot_read_is_marked_as_counting(monkeypatch):
    cog = _cog(monkeypatch, AsyncMock(return_value=dict(_SAVED)))
    ctx = MagicMock(metadata={})
    ctx.message.guild.id = 1
    ctx.message.channel.id = 5

    async def process(message):
        await ensure_loaded(cog, "1")
        return False

    cog._process_counting_message = process

    await CountingStage(cog).process(ctx)

    assert ctx.metadata["game_channel"] == "counting"


@pytest.mark.asyncio
async def test_a_failed_reaction_still_marks_the_move_as_counting(monkeypatch):
    cog = _cog(monkeypatch, AsyncMock(return_value={}))
    cog.count_data["1"] = dict(_SAVED)
    cog._process_counting_message = AsyncMock(side_effect=RuntimeError("discord"))
    ctx = MagicMock(metadata={})
    ctx.message.guild.id = 1
    ctx.message.channel.id = 5

    with pytest.raises(RuntimeError):
        await CountingStage(cog).process(ctx)

    assert ctx.metadata["game_channel"] == "counting"

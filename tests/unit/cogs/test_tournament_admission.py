"""Exercise real command and panel admission with deterministic waits."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientError


@pytest.mark.parametrize("first", ["rps", "blackjack"])
async def test_other_game_waits_for_the_same_guild_flag(monkeypatch, first):
    from cogs import blackjack_cog as bj
    from cogs import rps_tournament_cog as rps
    from cogs.blackjack import actions
    from cogs.rps_tournament import _helpers
    from services import tournament_state_service as flags

    pending = asyncio.Event()
    release = asyncio.Event()
    writes = []
    guild = SimpleNamespace(id=452)
    bot = SimpleNamespace(wait_until_ready=AsyncMock(), guilds=[guild])
    cog = rps.RockPaperScissorsCog(bot)
    channel = MagicMock(id=9)

    async def read(gid):
        return writes[-1] if writes else ""

    async def write(gid, kind):
        if kind == first:
            pending.set()
            await release.wait()
        writes.append(kind)

    monkeypatch.setattr(flags, "get_active", read)
    monkeypatch.setattr(flags, "set_active", write)
    monkeypatch.setattr(flags, "clear_active", AsyncMock())
    monkeypatch.setattr(rps.RpsTournament, "open", AsyncMock())
    monkeypatch.setattr(actions, "_tourn_embed", MagicMock())
    monkeypatch.delitem(bj._tournaments, guild.id, raising=False)

    async def register(kind):
        if kind == "rps":
            return await cog.open_sign_up(guild, channel, entry_fee=0)
        result = await actions.open_blackjack_tournament(MagicMock(id=1), guild, channel, bot)
        return result.ephemeral_message

    second = "blackjack" if first == "rps" else "rps"
    jobs = [asyncio.create_task(register(first))]
    try:
        await asyncio.wait_for(pending.wait(), 2)
        jobs.append(asyncio.create_task(register(second)))
        await asyncio.sleep(0)
        assert not jobs[1].done()
        # A third request can leave the queue without freeing the holder's lock.
        waiter = asyncio.create_task(register(second))
        await asyncio.sleep(0)
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter
        assert not flags.activation_lock(guild.id + 1).locked()
        release.set()
        accepted, refused = await asyncio.wait_for(asyncio.gather(*jobs), 2)
        assert not accepted and first in refused
        assert writes == [first]
        assert (guild.id in cog.tournaments) == (first == "rps")
        assert (guild.id in bj._tournaments) == (first == "blackjack")
        assert rps.RpsTournament.open.await_count == int(first == "rps")
        await _helpers.clear_stale_tournament_flag(bot, cog.tournaments)
        await bj.BlackjackCog(bot)._clear_stale_flag()
        flags.clear_active.assert_not_awaited()
    finally:
        release.set()
        await asyncio.gather(*jobs, return_exceptions=True)
        if game := bj._tournaments.pop(guild.id, None):
            game.timer_task.cancel()
            await asyncio.gather(game.timer_task, return_exceptions=True)


async def test_rps_fee_lookup_cannot_reserve_a_stale_slot(monkeypatch):
    from cogs import rps_tournament_cog as rps

    active = ""

    async def paid(gid):
        nonlocal active
        active = "blackjack"
        return 12

    async def flag(gid):
        return active

    cog = rps.RockPaperScissorsCog(MagicMock())
    monkeypatch.setattr(rps, "resolve_default_entry_fee", paid)
    monkeypatch.setattr(rps.tournament_state_service, "get_active", flag)
    monkeypatch.setattr(rps.tournament_state_service, "set_active", AsyncMock())
    channel = MagicMock(send=AsyncMock())
    refused = await cog.open_sign_up(SimpleNamespace(id=1), channel)
    assert "blackjack" in refused
    assert not cog.tournaments
    channel.send.assert_not_awaited()
    rps.tournament_state_service.set_active.assert_not_awaited()


@pytest.mark.parametrize("failure", [ConnectionError, ClientError])
async def test_lost_rps_post_releases_the_signup(monkeypatch, failure):
    from cogs import rps_tournament_cog as rps

    cog = rps.RockPaperScissorsCog(MagicMock())
    flags = rps.tournament_state_service
    monkeypatch.setattr(flags, "get_active", AsyncMock(return_value=""))
    monkeypatch.setattr(flags, "set_active", AsyncMock())
    monkeypatch.setattr(flags, "clear_active", AsyncMock())
    channel = MagicMock(send=AsyncMock(side_effect=failure))
    refused = await cog.open_sign_up(SimpleNamespace(id=1), channel, entry_fee=0)
    assert "closed" in refused
    assert not cog.tournaments
    flags.clear_active.assert_awaited_once_with(1)


@pytest.mark.parametrize("failure", [ConnectionError, ClientError])
async def test_failed_rps_seat_creation_uses_existing_cancellation_signal(monkeypatch, failure):
    from cogs.rps_tournament import _helpers

    monkeypatch.setattr(_helpers, "create_private_channel", AsyncMock(side_effect=failure))
    assert await _helpers.create_match_channel(MagicMock(), MagicMock(), MagicMock()) is None


async def test_cleanup_continues_after_a_disconnected_client():
    from utils.channels import delete_later

    channel = MagicMock(id=42, delete=AsyncMock(side_effect=ClientError()))
    await delete_later(channel, 0)
    channel.delete.assert_awaited_once()

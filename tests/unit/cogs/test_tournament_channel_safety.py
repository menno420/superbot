"""A server may have its own channels under any of the default game names."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
from aiohttp import ClientError
import pytest


@pytest.mark.parametrize("kind", ["blackjack", "rps"])
async def test_restart_recovers_flags_without_touching_lookalikes(monkeypatch, kind):
    from cogs import blackjack_cog as bj
    from cogs import rps_tournament_cog as rps
    from cogs.blackjack import schemas as bj_schemas
    from cogs.rps_tournament import schemas as rps_schemas
    from core.runtime import message_pipeline

    foreign = MagicMock(spec=discord.TextChannel)
    foreign.id = 73
    category = MagicMock(channels=[foreign])
    guild = SimpleNamespace(id=71)
    bot = SimpleNamespace(wait_until_ready=AsyncMock(), guilds=[guild])
    monkeypatch.setattr(bj.resources, "resolve_channel", lambda *a, **kw: category)
    monkeypatch.setattr(bj_schemas, "register_schemas", lambda: None)
    monkeypatch.setattr(rps_schemas, "register_schemas", lambda: None)
    monkeypatch.setattr(message_pipeline, "register", MagicMock())
    monkeypatch.setattr(rps, "_reset_bot_match_state", MagicMock())
    service = bj.tournament_state_service
    monkeypatch.setattr(service, "get_active", AsyncMock(return_value=kind))
    monkeypatch.setattr(service, "clear_active", AsyncMock())
    pending, deletions = [], []

    def schedule(name, job):
        if ":delete:" in name:
            deletions.append(name)
        if ":recover_" in name or ":delete:" in name:
            job.close()
        else:
            pending.append(job)

    monkeypatch.setattr(bj.tasks, "spawn", schedule)
    cog = bj.BlackjackCog(bot) if kind == "blackjack" else rps.RockPaperScissorsCog(bot)
    try:
        await cog.cog_load()
        while pending:
            await pending.pop(0)
    finally:
        for job in pending:
            job.close()
    service.clear_active.assert_awaited_once_with(71)
    foreign.send.assert_not_awaited()
    foreign.delete.assert_not_awaited()
    assert not deletions


@pytest.mark.parametrize("cancel", ["forbidden", "connection", "client", None])
async def test_only_created_channels_are_deleted_even_on_partial_launch(monkeypatch, cancel):
    from cogs import blackjack_cog as bj
    from views.blackjack import tournament_views as views

    game = bj._BjTournament(1, 10, 20, 0, 1, 5)
    game.players = {1, 2}
    bot = MagicMock()
    bot.get_channel.return_value = None
    bot.get_guild.return_value = None
    category = MagicMock(delete=AsyncMock())
    foreign, first, second = [
        MagicMock(id=uid, category=category, send=AsyncMock(), delete=AsyncMock())
        for uid in (10, 11, 12)
    ]
    category.channels = [foreign, first, second]
    failure = discord.Forbidden(MagicMock(status=403), "denied")
    if cancel == "connection":
        failure = ConnectionError("lost reply")
    elif cancel == "client":
        failure = ClientError("no response")
    create = AsyncMock(side_effect=[first, failure if cancel else second])
    monkeypatch.setattr(bj, "create_private_channel", create)
    monkeypatch.setattr(bj.resources, "resolve_member", MagicMock())
    monkeypatch.setattr(bj, "_start_tourn_round", AsyncMock())
    monkeypatch.setitem(bj._tournaments, 10, game)
    clear = AsyncMock()
    monkeypatch.setattr(bj.tournament_state_service, "clear_active", clear)
    payout = AsyncMock(return_value=SimpleNamespace(paid=False))
    monkeypatch.setattr(views.game_wager_workflow, "payout_tournament", payout)
    await bj._launch_tournament(game, MagicMock(), bot)
    if cancel:
        second.delete.assert_not_awaited()
        payout.assert_not_awaited()
    else:
        first.delete.assert_not_awaited()
        first.delete.side_effect = ConnectionError("lost reply")
        game.results = {1: 20, 2: 10}
        await views._check_tourn_done(game, bot)
        second.delete.assert_awaited_once()
        payout.assert_awaited_once()
    first.delete.assert_awaited_once()
    foreign.delete.assert_not_awaited()
    category.delete.assert_not_awaited()
    clear.assert_awaited_once_with(10)


async def test_last_rps_channel_does_not_own_its_category():
    from utils.channels import delete_later

    category = MagicMock(delete=AsyncMock())
    match = MagicMock(id=42, category=category, delete=AsyncMock())
    category.channels = [match]
    await delete_later(match, 0)
    match.delete.assert_awaited_once()
    category.delete.assert_not_awaited()

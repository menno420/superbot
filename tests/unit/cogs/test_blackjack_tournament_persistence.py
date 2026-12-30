"""PR G5 / P0-1 — blackjack tournament persists per-player entry fees.

Tournaments are the highest-stakes path in the cog: each player's
entry_fee is debited BEFORE any rounds run.  Since P0-1 the debit and
the recovery row are written together by
``services.game_wager_workflow.enter_tournament`` (one transaction), so
a crash can no longer leave the money in limbo.

The persistence design is per-player rows (one row per registered
participant) — avoids the "sentinel user_id for guild-wide state"
problem entirely.  Recovery refunds each row's ``bet`` (which equals
the entry_fee) in the transaction that removes the row.  Natural completion is handled by
``payout_tournament``: it credits the winner and deletes the rows in
one idempotent transaction, so a replay cannot double-pay.

The ``_save_tournament_entry`` / ``_clear_tournament_entry`` helpers
exercised below remain the row read/write primitives; P0-1 moved the
*money* atomicity into ``enter_tournament`` / ``payout_tournament``.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def _tournament_row(id_=1, version=1, *, guild_id=111, user_id=222, bet=100):
    return {
        "id": id_,
        "guild_id": guild_id,
        "user_id": user_id,
        "channel_id": 333,
        "subsystem": "blackjack_tournament",
        "state": {"bet": bet, "rounds": 5},
        "version": version,
        "updated_at": "2025-01-01",
    }


@pytest.mark.asyncio
async def test_save_tournament_entry_writes_bet_and_rounds():
    from cogs.blackjack_cog import (
        BLACKJACK_TOURNAMENT_SUBSYSTEM,
        BLACKJACK_TOURNAMENT_VERSION,
        _save_tournament_entry,
    )

    with patch(
        "cogs.blackjack._persistence.game_state_service.save",
        new_callable=AsyncMock,
    ) as mock_save:
        await _save_tournament_entry(
            guild_id=111,
            user_id=222,
            channel_id=333,
            entry_fee=100,
            rounds=5,
        )
    mock_save.assert_awaited_once()
    kwargs = mock_save.await_args.kwargs
    assert kwargs["subsystem"] == BLACKJACK_TOURNAMENT_SUBSYSTEM
    assert kwargs["version"] == BLACKJACK_TOURNAMENT_VERSION
    assert kwargs["guild_id"] == 111
    assert kwargs["user_id"] == 222
    assert kwargs["channel_id"] == 333
    assert kwargs["state"]["bet"] == 100  # matches G0 GC convention
    assert kwargs["state"]["rounds"] == 5


@pytest.mark.asyncio
async def test_save_tournament_entry_failure_is_logged_not_raised():
    from cogs.blackjack_cog import _save_tournament_entry

    with patch(
        "cogs.blackjack._persistence.game_state_service.save",
        new_callable=AsyncMock,
        side_effect=RuntimeError("DB down"),
    ):
        await _save_tournament_entry(
            guild_id=111,
            user_id=222,
            channel_id=333,
            entry_fee=100,
            rounds=5,
        )


@pytest.mark.asyncio
async def test_clear_tournament_entry_uses_natural_key():
    from cogs.blackjack_cog import (
        BLACKJACK_TOURNAMENT_SUBSYSTEM,
        _clear_tournament_entry,
    )

    with patch(
        "cogs.blackjack._persistence.game_state_service.clear",
        new_callable=AsyncMock,
    ) as mock_clear:
        await _clear_tournament_entry(
            guild_id=111,
            user_id=222,
            channel_id=333,
        )
    kwargs = mock_clear.await_args.kwargs
    assert kwargs["subsystem"] == BLACKJACK_TOURNAMENT_SUBSYSTEM
    assert kwargs["guild_id"] == 111
    assert kwargs["user_id"] == 222
    assert kwargs["channel_id"] == 333


@pytest.mark.asyncio
async def test_recover_blackjack_tournament_refunds_each_row():
    from cogs.blackjack_cog import BlackjackCog

    cog = BlackjackCog.__new__(BlackjackCog)
    rows = [
        _tournament_row(1, user_id=222, bet=100),
        _tournament_row(2, user_id=333, bet=50, version=999),
        _tournament_row(3, user_id=444, bet=0),
    ]
    with (
        patch("services.game_state_service.list_active_for_subsystem", return_value=rows),
        patch("services.game_wager_workflow.db.transaction", return_value=MagicMock()),
        patch("services.game_state_service.consume_for_recovery", return_value=True) as take,
        patch("services.economy_service.credit_in_txn", return_value=100) as credit,
        patch("services.game_wager_workflow._emit_balance", new=AsyncMock()),
    ):
        await cog._recover_blackjack_tournament()
    assert [c.args[0] for c in take.await_args_list] == rows
    # The fee survives a schema change. Free entries only need cleanup.
    assert [c.args[1:] for c in credit.await_args_list] == [(111, 222, 100), (111, 333, 50)]
    for call in credit.await_args_list:
        assert call.kwargs["reason"] == "blackjack_tournament:restart_refund"


@pytest.mark.asyncio
async def test_on_guild_remove_scopes_tournament_refunds():
    from cogs.blackjack_cog import BlackjackCog

    cog = BlackjackCog.__new__(BlackjackCog)
    guild = MagicMock(id=999)
    with (
        patch("services.game_state_service.list_active_for_subsystem", return_value=[]),
        patch("services.game_wager_workflow.recover_escrow") as recover,
    ):
        await cog.on_guild_remove(guild)
    recover.assert_any_await(
        "blackjack_tournament", guild_id=999, reason="blackjack_tournament:guild_remove_refund",
    )


@pytest.mark.asyncio
async def test_failed_results_message_releases_paid_tournament(monkeypatch):
    from views.blackjack import tournament_views as views

    game = views._BjTournament(host_id=1, guild_id=10, announce_id=20, entry_fee=50, rounds=1, duration_mins=5)
    game.players = {1, 2}
    game.results = {1: 20, 2: 18}
    bot = MagicMock()
    bot.get_guild.return_value = None
    bot.get_channel.return_value.send = AsyncMock(side_effect=ConnectionError())
    monkeypatch.setitem(views._tournaments, 10, game)
    payout = AsyncMock(return_value=MagicMock(paid=True, amount=100))
    clear = AsyncMock()
    monkeypatch.setattr(views.game_wager_workflow, "payout_tournament", payout)
    monkeypatch.setattr(views.tournament_state_service, "clear_active", clear)
    with pytest.raises(ConnectionError):
        await views._check_tourn_done(game, bot)
    await views._check_tourn_done(game, bot)
    assert 10 not in views._tournaments
    clear.assert_awaited_once_with(10)
    payout.assert_awaited_once()
    assert payout.await_args.kwargs["free_reward"] == 0


@pytest.mark.asyncio
async def test_no_members_available_returns_fees_instead_of_picking_a_winner(monkeypatch):
    from cogs import blackjack_cog as cog

    game = cog._BjTournament(host_id=1, guild_id=10, announce_id=20, entry_fee=50, rounds=1, duration_mins=5)
    game.players = {1, 2}
    bot = MagicMock()
    bot.get_channel.return_value.send = AsyncMock()
    monkeypatch.setattr(cog.resources, "resolve_member", MagicMock(return_value=None))
    monkeypatch.setattr(cog.game_wager_workflow, "enter_tournament", AsyncMock())
    refund = AsyncMock(return_value=1)
    monkeypatch.setattr(cog.game_wager_workflow, "recover_escrow", refund)
    monkeypatch.setattr(cog.tournament_state_service, "clear_active", AsyncMock())
    monkeypatch.setattr(cog, "_check_tourn_done", AsyncMock())
    await cog._launch_tournament(game, MagicMock(), bot)
    refund.assert_awaited_once()
    cog._check_tourn_done.assert_not_awaited()
    assert "1 of 2" in bot.get_channel.return_value.send.await_args.args[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("fee", [0, 50])
@pytest.mark.parametrize("stage", ["announcement", "welcome", "deal"])
async def test_no_deal_never_pays_a_winner(monkeypatch, fee, stage):
    import discord

    from cogs import blackjack_cog as cog
    from views.blackjack import tournament_views as views

    game = cog._BjTournament(
        host_id=1, guild_id=10, announce_id=20, entry_fee=fee, rounds=1, duration_mins=5
    )
    game.players = {1, 2}
    bot = MagicMock()
    error = discord.Forbidden(MagicMock(status=403), "denied")
    bot.get_channel.return_value.send = AsyncMock(
        side_effect=error if stage == "announcement" else None
    )
    channel = MagicMock(id=42, category=None, delete=AsyncMock())
    channel.send = AsyncMock(
        side_effect=[None, error, None, error] if stage == "deal" else error
    )
    monkeypatch.setattr(cog, "create_private_channel", AsyncMock(return_value=channel))
    monkeypatch.setattr(cog.resources, "resolve_member", MagicMock(return_value=MagicMock()))
    monkeypatch.setattr(views, "_active", {})
    monkeypatch.setitem(cog._tournaments, 10, game)
    monkeypatch.setattr(cog.game_wager_workflow, "enter_tournament", AsyncMock())
    refund, clear, payout = AsyncMock(return_value=2), AsyncMock(), AsyncMock()
    monkeypatch.setattr(cog.game_wager_workflow, "recover_escrow", refund)
    monkeypatch.setattr(cog.game_wager_workflow, "payout_tournament", payout)
    monkeypatch.setattr(cog.tournament_state_service, "clear_active", clear)
    await cog._launch_tournament(game, MagicMock(), bot)
    await views._check_tourn_done(game, bot)
    payout.assert_not_awaited()
    assert refund.await_count == int(bool(fee))
    clear.assert_awaited_once_with(10)
    assert 10 not in cog._tournaments
    assert not views._active
    assert channel.send.await_count == {"announcement": 0, "welcome": 2, "deal": 4}[stage]


@pytest.mark.asyncio
@pytest.mark.parametrize("fee", [0, 50])
async def test_missing_seat_cannot_beat_zero_chips(monkeypatch, fee):
    from cogs import blackjack_cog as cog
    from views.blackjack import tournament_views as views

    game = cog._BjTournament(
        host_id=1, guild_id=10, announce_id=20, entry_fee=fee, rounds=1, duration_mins=5
    )
    game.players = {1, 2}
    bot = MagicMock()
    bot.get_guild.return_value = None
    bot.get_channel.return_value.send = AsyncMock()
    channel = MagicMock(id=42, category=None, delete=AsyncMock(), send=AsyncMock())
    monkeypatch.setattr(cog, "create_private_channel", AsyncMock(return_value=channel))
    monkeypatch.setattr(cog.resources, "resolve_member", lambda guild, uid: MagicMock() if uid == 2 else None)
    monkeypatch.setattr(cog, "_start_tourn_round", AsyncMock())
    monkeypatch.setitem(cog._tournaments, 10, game)
    monkeypatch.setattr(cog.game_wager_workflow, "enter_tournament", AsyncMock())
    refund, clear = AsyncMock(return_value=2), AsyncMock()
    payout = AsyncMock(return_value=MagicMock(paid=True, amount=200))
    monkeypatch.setattr(cog.game_wager_workflow, "recover_escrow", refund)
    monkeypatch.setattr(cog.game_wager_workflow, "payout_tournament", payout)
    monkeypatch.setattr(cog.tournament_state_service, "clear_active", clear)
    await cog._launch_tournament(game, MagicMock(), bot)
    assert game.undelivered == {1}
    assert not game.results
    clear.assert_not_awaited()
    game.results[2] = 0
    await views._check_tourn_done(game, bot)
    await views._check_tourn_done(game, bot)
    if fee:
        refund.assert_awaited_once()
        payout.assert_not_awaited()
    else:
        refund.assert_not_awaited()
        payout.assert_awaited_once()
        assert payout.await_args.kwargs["winner_id"] == 2
    clear.assert_awaited_once_with(10)


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["finish", "next", "timeout"])
async def test_round_delivery_loss_finishes_once(monkeypatch, stage):
    import discord

    from views.blackjack import tournament_views as views

    rounds = 1 if stage == "finish" else 2
    game = views._BjTournament(
        host_id=1, guild_id=10, announce_id=20, entry_fee=50, rounds=rounds, duration_mins=5
    )
    game.players = {1, 2}
    game.results[2] = 0
    bot = MagicMock()
    bot.get_guild.return_value = None
    bot.get_channel.return_value.send = AsyncMock()
    channel = MagicMock(id=42, send=AsyncMock(side_effect=ConnectionError()))
    monkeypatch.setattr(views.resources, "resolve_member", MagicMock(return_value=None))
    monkeypatch.setitem(views._tournaments, 10, game)
    refund, clear = AsyncMock(return_value=2), AsyncMock()
    payout = AsyncMock(return_value=MagicMock(paid=True, amount=100))
    monkeypatch.setattr(views.game_wager_workflow, "recover_escrow", refund)
    monkeypatch.setattr(views.game_wager_workflow, "payout_tournament", payout)
    monkeypatch.setattr(views.tournament_state_service, "clear_active", clear)
    seat = views._TournPlayerState(1, 10, rounds, channel_id=42)
    hand = views._Game(1, 10, 0, tournament_chips=seat.chips, channel_id=42)
    monkeypatch.setattr(views, "_active", {(1, 10): hand})
    view = views._TournBlackjackView(hand, seat, channel, game, bot)
    view.message = AsyncMock()
    interaction = MagicMock()
    interaction.response.edit_message = AsyncMock(side_effect=ConnectionError())
    if stage == "timeout":
        await view.on_timeout()
    else:
        await view._finish_round(interaction, "Push", discord.Color.blue(), 0)
    await view.on_timeout()
    assert seat.done and seat.rounds_left == rounds - 1
    assert not views._active
    assert 10 not in views._tournaments
    channel.send.assert_awaited_once()
    clear.assert_awaited_once_with(10)
    if stage == "finish":
        payout.assert_awaited_once()
        assert payout.await_args.kwargs["winner_id"] == 1
        refund.assert_not_awaited()
    else:
        assert game.undelivered == {1}
        refund.assert_awaited_once()
        payout.assert_not_awaited()


@pytest.mark.parametrize("event", ["started", "duplicate"])
async def test_paid_registration_rechecks_the_roster_after_balance(monkeypatch, event):
    from cogs import blackjack_cog as cog
    from utils import tournaments

    game = cog._BjTournament(1, 10, 20, 50, 1, 5)

    async def balance(uid, guild_id):
        if event == "started":
            game.started = True
        else:
            game.players.add(uid)
        return 50

    monkeypatch.setattr(tournaments.db, "get_coins", balance)
    joined, _ = await game.try_join(3)
    assert not joined
    assert game.players == (set() if event == "started" else {3})


@pytest.mark.parametrize("second", ["panel", "command"])
async def test_racing_registrations_keep_first_tournament(monkeypatch, second):
    from cogs import blackjack_cog as cog
    from cogs.blackjack import actions

    first = cog._BjTournament(1, 10, 20, 50, 1, 5)
    monkeypatch.delitem(cog._tournaments, 10, raising=False)

    async def stale_read(guild_id):
        # The first registration finishes before this empty flag read returns.
        cog._tournaments[guild_id] = first
        return ""

    service = cog.tournament_state_service
    monkeypatch.setattr(service, "get_active", stale_read)
    monkeypatch.setattr(service, "set_active", AsyncMock())
    ctx = MagicMock(send=AsyncMock(return_value=MagicMock(add_reaction=AsyncMock())))
    ctx.guild.id = 10
    try:
        if second == "panel":
            result = await actions.open_blackjack_tournament(
                ctx.author, ctx.guild, ctx.channel, ctx.bot
            )
            assert result.ephemeral_message and result.tournament is None
        else:
            await cog.BlackjackCog.bjtournament.callback(MagicMock(), ctx, entry_fee=0)
            assert "already" in ctx.send.await_args.args[0]
        assert cog._tournaments[10] is first
        service.set_active.assert_not_awaited()
    finally:
        if game := cog._tournaments.pop(10, None):
            if game.timer_task:
                game.timer_task.cancel()


@pytest.mark.parametrize("fee", [0, 50])
async def test_empty_tournament_release_survives_notice_loss(monkeypatch, fee):
    from cogs import blackjack_cog as cog

    game = cog._BjTournament(1, 10, 20, fee, 1, 5)
    if fee:
        game.players.add(2)
    bot = MagicMock()
    bot.get_channel.return_value.send = AsyncMock(side_effect=ConnectionError())
    monkeypatch.setitem(cog._tournaments, 10, game)
    enter = AsyncMock(side_effect=cog.economy_service.InsufficientFundsError("no coins"))
    monkeypatch.setattr(cog.game_wager_workflow, "enter_tournament", enter)
    clear = AsyncMock()
    monkeypatch.setattr(cog.tournament_state_service, "clear_active", clear)
    with pytest.raises(ConnectionError):
        await cog._launch_tournament(game, MagicMock(), bot)
    assert enter.await_count == int(bool(fee))
    clear.assert_awaited_once_with(10)
    assert 10 not in cog._tournaments


@pytest.mark.parametrize("failure", [ConnectionError, asyncio.CancelledError])
async def test_interrupted_flag_write_drops_only_the_unpublished_registration(monkeypatch, failure):
    from cogs.blackjack import actions

    service = actions.tournament_state_service
    monkeypatch.setattr(service, "get_active", AsyncMock(return_value=""))
    monkeypatch.setattr(service, "set_active", AsyncMock(side_effect=failure))
    monkeypatch.setattr(service, "clear_active", AsyncMock())
    monkeypatch.delitem(actions._tournaments, 10, raising=False)
    with pytest.raises(failure):
        await actions.open_blackjack_tournament(
            MagicMock(), MagicMock(id=10), MagicMock(), MagicMock()
        )
    assert 10 not in actions._tournaments
    # Cannot know if a write committed. Never clear another active event.
    service.clear_active.assert_not_awaited()


async def test_stale_registration_timer_cannot_launch_a_replacement(monkeypatch):
    from cogs import blackjack_cog as cog
    from cogs.blackjack import actions

    monkeypatch.setattr(cog, "_launch_tournament", AsyncMock())
    monkeypatch.setattr(actions, "asyncio", SimpleNamespace(sleep=AsyncMock()))
    monkeypatch.setattr(cog.tournament_state_service, "get_active", AsyncMock(return_value=""))
    monkeypatch.setattr(cog.tournament_state_service, "set_active", AsyncMock())
    monkeypatch.delitem(cog._tournaments, 10, raising=False)
    result = await actions.open_blackjack_tournament(
        MagicMock(), MagicMock(id=10), MagicMock(), MagicMock()
    )
    try:
        current = cog._BjTournament(1, 10, 20, 50, 1, 5)
        cog._tournaments[10] = current
        await asyncio.wait_for(result.tournament.timer_task, timeout=1)
        cog._launch_tournament.assert_not_awaited()
        assert cog._tournaments[10] is current
    finally:
        cog._tournaments.pop(10, None)

"""Interruption and replay against real Postgres, using synthetic players."""

import asyncio
import os
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio

from services import game_state_cleanup, game_state_service, treasury_service
from services import game_wager_workflow as wager
from services.shop_purchase_workflow import purchase_unique_item
from utils import db
from utils.db import pool

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="needs test Postgres"
)
GUILD, USER, CHANNEL = 990_606, 990_607, 990_608
HAND = dict(guild_id=GUILD, user_id=USER, channel_id=CHANNEL, subsystem="test_recovery")


@pytest_asyncio.fixture(autouse=True)
async def wallet():
    await db.init()
    await pool.execute("DELETE FROM inventory WHERE guild_id=$1", (GUILD,))
    await pool.execute("DELETE FROM guild_treasury WHERE guild_id=$1", (GUILD,))
    try:
        await pool.execute("DELETE FROM game_state WHERE guild_id=$1", (GUILD,))
        await db.set_coins(USER, GUILD, 100)
        yield
    finally:
        await pool.execute("DELETE FROM game_state WHERE guild_id=$1", (GUILD,))
        await db.close()


async def deal():
    await wager.enter_tournament(**HAND, version=1, fee=40, reason="deal")


async def restart():
    return await wager.recover_escrow("test_recovery", reason="restart", guild_id=GUILD)


async def test_two_restarts_only_refund_once():
    await deal()
    assert await restart() == 1
    assert await restart() == 0
    assert await db.get_coins(USER, GUILD) == 100


async def test_recovery_races_normal_settlement():
    await deal()
    count, win = await asyncio.gather(
        restart(), wager.settle_solo(**HAND, gain=40, reason="win")
    )
    assert count + int(win.paid) == 1
    assert await db.get_coins(USER, GUILD) == (140 if win.paid else 100)
    assert await restart() == 0


@pytest.mark.parametrize("interrupt", [asyncio.CancelledError, ConnectionError])
async def test_failure_after_credit_rolls_back_both_legs(interrupt, monkeypatch):
    await deal()
    with monkeypatch.context() as m:
        m.setattr(db, "insert_economy_audit", AsyncMock(side_effect=interrupt()))
        if interrupt is asyncio.CancelledError:
            with pytest.raises(asyncio.CancelledError):
                await restart()
        else:
            assert await restart() == 0
    assert await db.get_coins(USER, GUILD) == 60
    assert await restart() == 1
    assert await db.get_coins(USER, GUILD) == 100


async def test_lost_confirmation_after_commit_does_not_repeat_refund(monkeypatch):
    await deal()
    monkeypatch.setattr(
        wager, "_emit_balance", AsyncMock(side_effect=asyncio.CancelledError())
    )
    with pytest.raises(asyncio.CancelledError):
        await restart()
    assert await restart() == 0
    assert await db.get_coins(USER, GUILD) == 100


async def test_gc_skips_refreshed_checkpoint_and_display_bets(monkeypatch):
    await deal()
    await pool.execute(
        "UPDATE game_state SET updated_at=now()-interval '2 days' WHERE guild_id=$1",
        (GUILD,),
    )
    old = await game_state_service.list_active_for_subsystem(
        "test_recovery", guild_id=GUILD
    )
    await wager.raise_stake(**HAND, version=1, extra=10, reason="raise")
    for mode in ("blackjack_pvp", "rps_pvp_pending"):
        await game_state_service.save(GUILD, USER, CHANNEL, mode, {"bet": 40})
    stale = [dict(old[0], subsystem="test_recovery")]
    for mode in ("blackjack_pvp", "rps_pvp_pending"):
        rows = await game_state_service.list_active_for_subsystem(mode, guild_id=GUILD)
        stale.append(dict(rows[0], subsystem=mode))
    monkeypatch.setattr(game_state_service, "list_stale", AsyncMock(return_value=stale))
    result = await game_state_cleanup.sweep_stale_game_state()
    assert (result.removed, result.refunded) == (2, 0)
    assert await db.get_coins(USER, GUILD) == 50
    assert await restart() == 1
    assert await db.get_coins(USER, GUILD) == 100


async def test_purchase_replay_after_lost_reply(monkeypatch):
    async def buy():
        return await purchase_unique_item(GUILD, USER, "test_item", 60, actor_id=USER)

    with monkeypatch.context() as m:
        m.setattr(wager.bus, "emit", AsyncMock(side_effect=ConnectionError()))
        with pytest.raises(ConnectionError):
            await buy()
    assert (await buy()).already_owned
    assert await db.get_inventory(USER, GUILD) == {"test_item": 1}
    assert await db.get_coins(USER, GUILD) == 40


async def test_double_click_and_insufficient_funds():
    async def buy(item):
        return await purchase_unique_item(GUILD, USER, item, 60)

    results = await asyncio.gather(buy("a"), buy("a"))
    assert sum(r.ok for r in results) == 1
    assert (await buy("b")).insufficient
    assert await db.get_inventory(USER, GUILD) == {"a": 1}
    assert await db.get_coins(USER, GUILD) == 40


async def test_disbursement_locks_wallet_before_funds(monkeypatch):
    import asyncpg

    assert (await treasury_service.contribute(GUILD, USER, 40)).success
    debit = db.try_debit_treasury

    async def probe(*args, **kwargs):
        # A competing contribution cannot take the wallet at this point.
        with pytest.raises(asyncpg.LockNotAvailableError):
            async with db.transaction() as other:
                await other.execute("SET LOCAL lock_timeout = '100ms'")
                await db.try_debit_coins(USER, GUILD, 1, conn=other)
        return await debit(*args, **kwargs)

    monkeypatch.setattr(db, "try_debit_treasury", probe)
    result = await treasury_service.disburse(GUILD, 123, USER, 30)
    assert result.success and result.user_balance == 90
    assert await treasury_service.get_balance(GUILD) == 10


async def test_underfunded_disbursement_does_not_create_wallet():
    target = USER + 27
    key = (GUILD, target)
    await pool.execute("DELETE FROM xp WHERE guild_id=$1 AND user_id=$2", key)
    result = await treasury_service.disburse(GUILD, 123, target, 1)
    assert not result.success and result.treasury_balance == 0
    assert await pool.fetchone(
        "SELECT coins FROM xp WHERE guild_id=$1 AND user_id=$2", key
    ) is None


async def test_treasury_cannot_distribute_the_same_contribution_twice():
    other = USER + 1
    await db.set_coins(other, GUILD, 0)
    assert (await treasury_service.contribute(GUILD, USER, 100)).success
    results = await asyncio.gather(
        *(
            treasury_service.disburse(GUILD, 123, member, 100)
            for member in (USER, other)
        )
    )
    assert sum(r.success for r in results) == 1
    assert await treasury_service.get_balance(GUILD) == 0
    assert sorted([await db.get_coins(member, GUILD) for member in (USER, other)]) == [
        0,
        100,
    ]
    row = await pool.fetchone(
        """SELECT actor_id, user_id FROM economy_audit_log
           WHERE guild_id=$1 AND reason='treasury:disburse' ORDER BY id DESC LIMIT 1""",
        (GUILD,),
    )
    assert row["actor_id"] == 123
    assert row["user_id"] == (USER if results[0].success else other)


async def test_repeated_entry_cannot_overwrite_an_unsettled_stake():
    results = await asyncio.gather(deal(), deal(), return_exceptions=True)
    assert sum(isinstance(r, wager.WagerAlreadyOpenError) for r in results) == 1
    assert await db.get_coins(USER, GUILD) == 60
    assert await restart() == 1
    assert await db.get_coins(USER, GUILD) == 100


async def test_old_opponent_cannot_consume_a_different_match():
    other = USER + 1
    await db.set_coins(other, GUILD, 100)
    match = dict(
        guild_id=GUILD,
        channel_id=CHANNEL,
        subsystem="test_recovery",
        p1_id=USER,
        p2_id=other,
        reason="match",
    )
    escrow = await wager.open_pvp_wager(**match, stake=40, version=1)
    match["match_id"] = escrow.match_id
    old = dict(match, p2_id=USER + 2)
    assert not (await wager.settle_pvp(**old, winner_id=USER)).paid
    assert not (await wager.refund_pvp(**old)).paid
    assert not (await wager.settle_pvp(**match, winner_id=USER + 2)).paid
    paid = await asyncio.gather(
        *(wager.settle_pvp(**match, winner_id=USER) for _ in range(2))
    )
    assert sorted(p.amount for p in paid) == [0, 80]
    assert await db.get_coins(USER, GUILD) == 140
    assert await db.get_coins(other, GUILD) == 60


async def test_missing_tournament_winner_leaves_the_stake_recoverable():
    await deal()
    assert not (
        await wager.payout_tournament(
            guild_id=GUILD, subsystem="test_recovery", winner_id=None, reason="win"
        )
    ).paid
    assert await restart() == 1
    assert await db.get_coins(USER, GUILD) == 100


async def test_disconnect_before_audit_returns_checkpoint_to_pool(monkeypatch):
    await deal()

    async def lose_connection(*args, conn, **kwargs):
        # Disconnect this test's own checkout before the transaction can commit.
        conn.terminate()
        raise ConnectionError("lost database connection")

    with monkeypatch.context() as m:
        m.setattr(db, "insert_economy_audit", lose_connection)
        assert await restart() == 0
    assert await db.get_coins(USER, GUILD) == 60
    assert await restart() == 1
    assert await db.get_coins(USER, GUILD) == 100


async def test_one_recipe_produces_one_item_and_one_xp_award(monkeypatch):
    from services import game_xp_service, mining_workflow

    materials = {"wood": 2, "stone": 3}
    await db.set_mining_inventory(str(USER), GUILD, materials)
    game = game_xp_service.GAME_CRAFTING
    before = await db.get_game_xp_row(USER, GUILD, game)

    async def craft():
        return await mining_workflow.craft(USER, GUILD, "pickaxe")

    with monkeypatch.context() as m:
        m.setattr(
            game_xp_service, "award", AsyncMock(side_effect=asyncio.CancelledError())
        )
        with pytest.raises(asyncio.CancelledError):
            await craft()
    assert await db.get_mining_inventory(str(USER), GUILD) == materials
    results = await asyncio.gather(craft(), craft())
    assert sum(r.ok for r in results) == 1
    inventory = await db.get_mining_inventory(str(USER), GUILD)
    assert {k: v for k, v in inventory.items() if v} == {"pickaxe": 1}
    after = await db.get_game_xp_row(USER, GUILD, game)
    assert after["xp"] > before["xp"]


@pytest.mark.parametrize("route", ["prefix", "panel", "replay"])
async def test_unshown_hand_refunds_stake_and_releases_member(route, monkeypatch):
    from unittest.mock import MagicMock

    from cogs.blackjack import actions
    from cogs.blackjack_cog import BlackjackCog
    from views.blackjack import solo_view
    from views.games import blackjack_panel

    ctx = MagicMock()
    ctx.guild.id = ctx.guild_id = GUILD
    ctx.channel.id = CHANNEL
    ctx.user.id = ctx.author.id = USER
    monkeypatch.setattr(actions, "_is_blackjack", lambda cards: False)
    if route == "prefix":
        ctx.send = AsyncMock(side_effect=ConnectionError())
        with pytest.raises(ConnectionError):
            await BlackjackCog.blackjack.callback(MagicMock(), ctx, bet=40)
    elif route == "panel":
        ctx.response.edit_message = AsyncMock(side_effect=asyncio.CancelledError())
        with pytest.raises(asyncio.CancelledError):
            await blackjack_panel._spawn_solo(ctx, 40)
    else:
        monkeypatch.setattr(solo_view, "safe_defer", AsyncMock(return_value=True))
        monkeypatch.setattr(solo_view, "safe_edit", AsyncMock(return_value=False))
        view = solo_view._BlackjackSoloResultView(USER, GUILD, 40, None)
        await view._replay(ctx)
    assert (USER, GUILD) not in actions._active
    assert await db.get_coins(USER, GUILD) == 100
    assert not await game_state_service.list_active_for_subsystem(
        actions.BLACKJACK_SOLO_STAKE_SUBSYSTEM, guild_id=GUILD
    )


async def test_recovered_hand_cannot_be_charged_for_a_late_double():
    await deal()
    await restart()
    with pytest.raises(ValueError, match="no longer"):
        await wager.raise_stake(**HAND, version=1, extra=40, reason="late double")
    assert await db.get_coins(USER, GUILD) == 100
    assert await restart() == 0


async def test_tournament_cannot_take_a_different_roster_or_pay_twice():
    await deal()
    payout = dict(
        guild_id=GUILD, subsystem="test_recovery", winner_id=USER, reason="win"
    )
    for roster in (set(), {USER, USER + 1}):
        assert not (
            await wager.payout_tournament(**payout, expected_players=roster)
        ).paid
    assert await db.get_coins(USER, GUILD) == 60
    results = await asyncio.gather(
        *(wager.payout_tournament(**payout, expected_players={USER}) for _ in range(2))
    )
    assert sorted(result.amount for result in results) == [0, 40]
    assert await db.get_coins(USER, GUILD) == 100


async def test_second_duelist_interruption_rolls_back_first_xp(monkeypatch):
    from types import SimpleNamespace
    from cogs import deathmatch_cog as dm

    xp = dm.game_xp_service
    first = SimpleNamespace(id=USER, bot=False, display_name="A")
    second = SimpleNamespace(id=USER + 1, bot=False, display_name="B")
    award = xp.award
    before = await db.get_game_xp_row(USER, GUILD, xp.GAME_DUEL)

    async def interrupted(guild_id, user_id, **kwargs):
        if user_id == second.id:
            raise asyncio.CancelledError
        return await award(guild_id, user_id, **kwargs)

    monkeypatch.setattr(xp, "award", interrupted)
    monkeypatch.setattr(xp, "emit_award_events", AsyncMock())
    with pytest.raises(asyncio.CancelledError):
        await dm._award_duel_xp(GUILD, first, second, winner=first)
    assert await db.get_game_xp_row(USER, GUILD, xp.GAME_DUEL) == before
    xp.emit_award_events.assert_not_awaited()


@pytest.mark.parametrize("start", [94, 98])
async def test_two_games_share_one_level_boundary(start, monkeypatch):
    import asyncpg

    from services import game_xp_service as xp, score_service

    player = USER + 10
    for table in ("game_xp", "score_totals", "score_days"):
        await pool.execute(
            f"DELETE FROM {table} WHERE guild_id=$1 AND user_id=$2", (GUILD, player)
        )
    day = score_service.score_day()
    await db.add_game_xp(player, GUILD, xp.GAME_FARM, start, day=day)
    emit = AsyncMock()
    monkeypatch.setattr(xp.bus, "emit", emit)

    async def fish(conn):
        return await xp.award(
            GUILD, player, game=xp.GAME_FISHING, action="fish", trains={}, conn=conn
        )

    async with db.transaction() as first:
        mined = await xp.award(
            GUILD, player, game=xp.GAME_MINING, action="mine", trains={}, conn=first
        )
        # The second game has no row to contend with. Only the shared lock
        # can keep it from reading the pre-mining level before commit.
        with pytest.raises(asyncpg.LockNotAvailableError):
            async with db.transaction() as second:
                await second.execute("SET LOCAL lock_timeout = '100ms'")
                await fish(second)
    await xp.emit_award_events(mined)
    async with db.transaction() as retry:
        caught = await fish(retry)
    await xp.emit_award_events(caught)

    assert [mined.shared_total, caught.shared_total] == [start + 3, start + 8]
    assert await db.get_total_xp(player, GUILD) == start + 8
    assert (await score_service.amounts(GUILD, score_service.GAME_XP, [player], day)) == {player: 8}
    assert [call.args[0] for call in emit.await_args_list].count(xp.EVT_GAME_LEVEL_UP) == 1


@pytest.mark.parametrize("failure", [asyncio.CancelledError, RuntimeError])
async def test_standalone_game_xp_training_interruption_rolls_back(failure, monkeypatch):
    from services import game_xp_service as xp, score_service

    player = USER + 11
    day = score_service.score_day()

    async def balances():
        return (
            await db.get_game_xp_row(player, GUILD, xp.GAME_FISHING),
            await score_service.amounts(GUILD, score_service.GAME_XP, [player], day),
        )

    before = await balances()
    monkeypatch.setattr(xp.character_service, "train", AsyncMock(side_effect=failure()))
    with pytest.raises(failure):
        await xp.award(GUILD, player, game=xp.GAME_FISHING, action="fish")
    assert await balances() == before


async def test_reversed_wager_does_not_hold_high_wallet_before_low(monkeypatch):
    high = USER + 1
    await db.set_coins(high, GUILD, 100)
    original = wager.economy_service.debit_in_txn

    async def debit(conn, guild_id, user_id, amount, **kwargs):
        if user_id == USER:
            # At the first low-ID debit a competing transfer can still
            # acquire both wallets. The old order already held the high one.
            async with db.transaction() as other:
                await other.execute("SET LOCAL lock_timeout = '100ms'")
                for player in (USER, high):
                    await db.credit_coins(player, GUILD, 0, conn=other)
        return await original(conn, guild_id, user_id, amount, **kwargs)

    monkeypatch.setattr(wager.economy_service, "debit_in_txn", debit)
    await wager.open_pvp_wager(
        guild_id=GUILD,
        channel_id=CHANNEL,
        subsystem="test_recovery",
        version=1,
        p1_id=high,
        p2_id=USER,
        stake=40,
        reason="test",
    )
    assert await db.get_coins(USER, GUILD) == await db.get_coins(high, GUILD) == 60


@pytest.mark.parametrize("stake", [25, 40])
@pytest.mark.parametrize("reverse", [True, False])
async def test_old_result_cannot_consume_rematch(stake, reverse):
    other = USER + 1
    await db.set_coins(other, GUILD, 100)
    match = dict(
        guild_id=GUILD,
        channel_id=CHANNEL,
        subsystem="test_recovery",
        p1_id=USER,
        p2_id=other,
        reason="match",
    )
    first = await wager.open_pvp_wager(**match, stake=40, version=1)
    old = dict(match, match_id=first.match_id)
    assert (await wager.refund_pvp(**old)).amount == 80
    rematch = dict(match, p1_id=other, p2_id=USER) if reverse else match
    second = await wager.open_pvp_wager(**rematch, stake=stake, version=1)
    assert first.match_id and second.match_id and first.match_id != second.match_id
    assert not (await wager.settle_pvp(**old, winner_id=USER)).paid
    assert not (await wager.refund_pvp(**old)).paid
    assert not (await wager.refund_pvp(**match)).paid
    assert [await db.get_coins(uid, GUILD) for uid in (USER, other)] == [
        100 - stake
    ] * 2
    assert (
        await wager.settle_pvp(**rematch, match_id=second.match_id, winner_id=other)
    ).amount == 2 * stake
    assert [await db.get_coins(uid, GUILD) for uid in (USER, other)] == [
        100 - stake,
        100 + stake,
    ]


async def test_reentry_does_not_wait_on_settlement_with_wallet_locked():
    await deal()
    # A payout holds the checkpoint and needs this wallet next. A new deal
    # already holds that wallet. Waiting for the checkpoint would deadlock.
    async with db.transaction() as conn:
        assert await game_state_service.fetch_rows_for_update(
            GUILD, "test_recovery", conn=conn, channel_id=CHANNEL, user_ids=[USER]
        )
        with pytest.raises(wager.WagerAlreadyOpenError):
            await asyncio.wait_for(deal(), timeout=2)
    assert await db.get_coins(USER, GUILD) == 60
    assert await restart() == 1
    assert await db.get_coins(USER, GUILD) == 100


async def test_stale_rps_sweep_cannot_clear_a_rematch_with_identical_state(monkeypatch):
    from unittest.mock import MagicMock

    from cogs.rps_tournament import _persistence
    from views.rps._helpers import RPS_PVP_PENDING_SUBSYSTEM as pending
    from views.rps.pvp_challenge import _RpsPvpChallengeView
    from views.rps.pvp_play import _RpsPvpPlayView

    # No foreign key can refer to these disposable checkpoint identities.
    assert not await pool.fetchone(
        "SELECT 1 FROM pg_constraint WHERE contype='f' AND confrelid='game_state'::regclass",
        (),
    )
    a, b = MagicMock(id=USER), MagicMock(id=USER + 1)
    channel = MagicMock(id=CHANNEL)
    press = MagicMock(channel_id=CHANNEL)
    challenge = _RpsPvpChallengeView(a, b, GUILD, 0)
    play = _RpsPvpPlayView(a, b, GUILD, 0, channel)
    listed = game_state_service.list_active_for_subsystem

    for save in (lambda: challenge._checkpoint(press), play._save_choices):
        await save()
        old, = await listed(pending, guild_id=GUILD)
        await save()
        # Force equal times. Payload, channel, players and version are identical.
        await pool.execute(
            "UPDATE game_state SET updated_at=$1 WHERE guild_id=$2 AND subsystem=$3",
            (old["updated_at"], GUILD, pending),
        )
        with monkeypatch.context() as patch:
            patch.setattr(game_state_service, "list_active_for_subsystem", AsyncMock(return_value=[old]))
            await _persistence.recover_rps_pvp_pending()
        current, = await listed(pending, guild_id=GUILD)
        assert current["id"] != old["id"]
        assert current["updated_at"] == old["updated_at"]
        assert current["state"] == old["state"]
        await game_state_service.clear_by_id(current["id"])
        assert not await listed(pending, guild_id=GUILD)

    # The default path preserves row identity and opaque payload semantics.
    for value in (1, 2):
        await game_state_service.save(**HAND, state={"opaque": [value]})
        row, = await listed(HAND["subsystem"], guild_id=GUILD)
        if value == 1:
            first = row["id"]
        assert row["id"] == first and row["state"] == {"opaque": [value]}

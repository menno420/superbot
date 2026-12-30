"""game_xp_service — award table, soft cap, shared-level derivation, events."""

from __future__ import annotations

from unittest.mock import ANY, AsyncMock, patch

import pytest

from core.events_catalogue import KNOWN_EVENTS
from services import game_xp_service as gx
from utils import db

pytestmark = pytest.mark.usefixtures("scorebook")


def test_events_are_catalogued():
    assert gx.EVT_GAME_XP_AWARDED in KNOWN_EVENTS
    assert gx.EVT_GAME_LEVEL_UP in KNOWN_EVENTS


def test_award_table_v1():
    assert gx.xp_for_action("mine") == 3
    assert gx.xp_for_action("mine", depth=3) == 6  # depth-scaled
    assert gx.xp_for_action("harvest") == 2
    assert gx.xp_for_action("harvest", depth=3) == 2  # NOT depth-scaled
    assert gx.xp_for_action("explore", depth=2) == 6
    assert gx.xp_for_action("depth_record") == 25
    assert gx.xp_for_action("craft") == 8
    assert gx.xp_for_action("quick_craft") == 8
    assert gx.xp_for_action("repair") == 3
    # Money moves never award XP — selling/buying can't farm the track.
    assert gx.xp_for_action("sell") == 0
    assert gx.xp_for_action("buy") == 0


@pytest.mark.asyncio
async def test_zero_xp_action_returns_none_without_writes():
    with patch.object(gx.db, "add_game_xp", AsyncMock()) as add:
        result = await gx.award(1, 2, game="mining", action="sell")
    assert result is None
    add.assert_not_called()


@pytest.fixture
def award_pool(xp_transaction, monkeypatch):
    monkeypatch.setattr(db, "lock_game_xp", AsyncMock())
    return xp_transaction


def _db_patches(*, day_xp=0, day_matches=True, total_before=0, game_total=10):
    import datetime

    today = datetime.datetime.now(datetime.timezone.utc).date()
    row = {
        "xp": 0,
        "day": today if day_matches else None,
        "day_xp": day_xp,
    }
    return (
        patch.object(
            gx.db,
            "get_game_xp_row",
            AsyncMock(return_value=row),
        ),
        patch.object(
            gx.db,
            "get_total_xp",
            AsyncMock(return_value=total_before),
        ),
        patch.object(
            gx.db,
            "add_game_xp",
            AsyncMock(return_value=game_total),
        ),
    )


@pytest.mark.asyncio
async def test_award_full_rate_under_the_daily_cap(award_pool):
    p_row, p_total, p_add = _db_patches(day_xp=0)
    with p_row, p_total, p_add as add:
        result = await gx.award(99, 1, game="mining", action="mine", depth=2)
    assert result is not None
    assert result.amount == 5  # 3 + depth 2, full rate
    db.lock_game_xp.assert_awaited_once_with(1, 99, conn=award_pool)
    assert add.await_args.kwargs["conn"] is award_pool
    assert add.await_args.args[3] == 5


@pytest.mark.asyncio
async def test_award_capped_rate_past_the_daily_cap_floors_at_one(award_pool):
    p_row, p_total, p_add = _db_patches(day_xp=gx.DAILY_SOFT_CAP)
    with p_row, p_total, p_add:
        big = await gx.award(99, 1, game="mining", action="depth_record")
        small = await gx.award(99, 1, game="crafting", action="repair")
    assert big is not None and big.amount == int(25 * gx.CAPPED_RATE)  # 6
    assert small is not None and small.amount == 1  # floor 1, never zero


@pytest.mark.asyncio
async def test_day_rollover_resets_the_cap(award_pool):
    p_row, p_total, p_add = _db_patches(
        day_xp=gx.DAILY_SOFT_CAP * 2,
        day_matches=False,  # yesterday's counter
    )
    with p_row, p_total, p_add:
        result = await gx.award(99, 1, game="mining", action="mine")
    assert result is not None
    assert result.amount == 3  # full rate again


@pytest.mark.asyncio
async def test_shared_level_derivation_matches_level_progress(award_pool):
    # Level 0 needs 100 XP; start at 98, award 3 → crosses into level 1.
    p_row, p_total, p_add = _db_patches(total_before=98)
    with p_row, p_total, p_add:
        result = await gx.award(99, 1, game="mining", action="mine")
    assert result is not None
    assert result.shared_total == 101
    expected_level, _, _ = db.level_progress(101)
    assert result.level == expected_level == 1
    assert result.leveled_up is True
    assert "Level 1" in result.note


@pytest.mark.asyncio
async def test_award_passes_the_workflow_conn_through():
    sentinel = object()
    p_row, p_total, p_add = _db_patches()
    with (
        p_row as row, p_total as total, p_add as add,
        patch.object(gx.db, "lock_game_xp", AsyncMock()) as lock,
    ):
        await gx.award(99, 1, game="mining", action="mine", conn=sentinel)
    lock.assert_awaited_once_with(1, 99, conn=sentinel)
    assert row.await_args.kwargs["conn"] is sentinel
    assert total.await_args.kwargs["conn"] is sentinel
    assert add.await_args.kwargs["conn"] is sentinel


@pytest.mark.asyncio
async def test_emit_award_events_emits_both_on_level_up():
    award = gx.GameXpAward(
        guild_id=99,
        user_id=1,
        game="mining",
        action="mine",
        amount=3,
        game_total=3,
        shared_total=101,
        level=1,
        leveled_up=True,
    )
    with patch.object(gx.bus, "emit", AsyncMock()) as emit:
        await gx.emit_award_events(award)
    events = [c.args[0] for c in emit.await_args_list]
    assert events == [gx.EVT_GAME_XP_AWARDED, gx.EVT_GAME_LEVEL_UP]


@pytest.mark.asyncio
async def test_world_identity_global_level_from_summed_total():
    # 70 mining + 40 crafting = 110 shared → level 1 (level 0 needs 100).
    with patch.object(
        gx.db,
        "get_game_xp",
        AsyncMock(return_value={"mining": 70, "crafting": 40}),
    ):
        identity = await gx.world_identity(99, 1)
    assert identity.global_total == 110
    assert identity.global_level == db.level_progress(110)[0] == 1
    assert identity.has_progress is True


@pytest.mark.asyncio
async def test_world_identity_per_game_levels_and_ordering():
    # Each game's level derives from its OWN xp; standings are highest-xp first.
    with patch.object(
        gx.db,
        "get_game_xp",
        AsyncMock(return_value={"mining": 250, "fishing": 30, "crafting": 30}),
    ):
        identity = await gx.world_identity(99, 1)
    games = [s.game for s in identity.per_game]
    assert games[0] == "mining"  # highest xp first
    # Ties (fishing/crafting both 30) break on game key — deterministic order.
    assert games[1:] == ["crafting", "fishing"]
    mining = identity.per_game[0]
    assert mining.level == db.level_progress(250)[0]
    assert mining.label == "Mining" and mining.emoji == "⛏️"


@pytest.mark.asyncio
async def test_world_identity_empty_has_no_progress():
    with patch.object(gx.db, "get_game_xp", AsyncMock(return_value={})):
        identity = await gx.world_identity(99, 1)
    assert identity.global_total == 0
    assert identity.global_level == 0
    assert identity.per_game == ()
    assert identity.has_progress is False


def test_game_display_falls_back_for_unknown_game():
    assert gx.game_display("mining") == ("⛏️", "Mining")
    emoji, label = gx.game_display("deep_sea")
    assert emoji == "🎮" and label == "Deep Sea"


@pytest.mark.asyncio
async def test_emit_award_events_skips_level_up_when_not_crossed():
    award = gx.GameXpAward(
        guild_id=99,
        user_id=1,
        game="mining",
        action="mine",
        amount=3,
        game_total=3,
        shared_total=3,
        level=0,
        leveled_up=False,
    )
    with patch.object(gx.bus, "emit", AsyncMock()) as emit:
        await gx.emit_award_events(award)
    emit.assert_awaited_once_with(
        gx.EVT_GAME_XP_AWARDED,
        guild_id=99,
        user_id=1,
        game="mining",
        action="mine",
        amount=3,
        total=ANY,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("start", [94, 98])
@pytest.mark.parametrize("standalone", [False, True])
async def test_two_games_cross_one_shared_level(monkeypatch, start, standalone):
    """Both read the old total without a transaction lock: zero or two notices."""
    import asyncio
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    total = start
    lock = asyncio.Lock()

    async def read(*args, **kwargs):
        snapshot = total
        await asyncio.sleep(0)  # let the second game try to read before the write
        return snapshot

    async def add(user, guild, game, amount, **kwargs):
        nonlocal total
        total += amount
        return amount

    @asynccontextmanager
    async def transaction():
        conn = SimpleNamespace(locked=False)

        async def execute(query, key):
            assert "pg_advisory_xact_lock" in query
            assert key == "game_xp:1:2"
            await lock.acquire()
            conn.locked = True

        conn.execute = execute
        try:
            yield conn
        finally:
            if conn.locked:
                lock.release()

    async def play(game, action):
        if standalone:
            return await gx.award(1, 2, game=game, action=action)
        async with transaction() as conn:
            return await gx.award(1, 2, game=game, action=action, conn=conn)

    monkeypatch.setattr(db, "transaction", transaction)
    monkeypatch.setattr(db, "get_total_xp", read)
    monkeypatch.setattr(db, "add_game_xp", add)
    monkeypatch.setattr(db, "get_game_xp_row", AsyncMock(return_value={"day": None}))
    awards = await asyncio.gather(play("mining", "mine"), play("fishing", "fish"))
    assert total == start + 8
    assert sum(a.leveled_up for a in awards) == 1
    assert max(a.shared_total for a in awards) == total


@pytest.mark.asyncio
async def test_daily_counter_and_score_use_same_utc_day(award_pool):
    from datetime import date

    sunday = date(2026, 12, 27)
    row, total, write = _db_patches()
    with (
        row, total, write as stored,
        patch.object(gx.score_service, "score_day", side_effect=[sunday, date(2026, 12, 28)]),
        patch("utils.db.scores.add", AsyncMock()) as tally,
    ):
        await gx.award(1, 2, game="fishing", action="fish")
    assert stored.await_args.kwargs["day"] == tally.await_args.args[5] == sunday

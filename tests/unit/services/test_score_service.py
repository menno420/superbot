"""The scorebook's rules: periods, what counts, and who is left out."""

from __future__ import annotations

from collections import deque
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from cogs import community_spotlight_cog as spotlight
from cogs import karma_cog
from services import (
    level_up_feed,
    economy_service,
    karma_service,
    mining_workflow,
    score_service,
    xp_service,
)
from services.rank_providers import get_provider, provider_names

GUILD, ANN, BEN, CAS = 42, 1, 2, 3


def _guild(*, chunked: bool = False, here: tuple[int, ...] = ()) -> MagicMock:
    guild = MagicMock(spec=discord.Guild)
    guild.id = GUILD
    guild.chunked = chunked
    guild.get_member = lambda uid: (
        MagicMock(display_name=f"M{uid}") if uid in here else None
    )
    return guild


def test_a_week_starts_on_monday_and_a_month_on_the_first():
    wednesday = date(2026, 12, 23)
    assert score_service.since(score_service.WEEK, wednesday) == date(2026, 12, 21)
    assert score_service.since(score_service.WEEK, date(2026, 12, 21)) == date(
        2026,
        12,
        21,
    )
    assert score_service.since(score_service.MONTH, wednesday) == date(2026, 12, 1)
    assert score_service.since(score_service.ALL_TIME, wednesday) is None


@pytest.mark.parametrize(
    ("reason", "earned"),
    [
        ("work:miner", True),
        ("daily", True),
        ("mining:sell_ore", True),
        ("farm:collect", True),
        ("blackjack:solo_win", False),
        ("rps:pvp_escrow_refund", False),
        ("gift", False),
    ],
)
def test_only_worked_for_coins_are_earned(reason, earned):
    assert score_service.is_earned(reason) is earned


@pytest.mark.asyncio
async def test_nothing_and_no_server_are_not_counted(scorebook):
    await score_service.add(GUILD, ANN, score_service.FISH, 0)
    await score_service.add(GUILD, ANN, score_service.ORES, -4)
    await score_service.add(0, ANN, score_service.DEATHMATCH)
    assert scorebook.added == []


@pytest.mark.asyncio
async def test_a_failure_never_breaks_the_action_but_does_break_a_transaction():
    broken = AsyncMock(side_effect=RuntimeError("down"))
    with patch("utils.db.scores.add", broken):
        await score_service.add(GUILD, ANN, score_service.RPS)
        with pytest.raises(RuntimeError):
            await score_service.add(GUILD, ANN, score_service.FISH, conn=MagicMock())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("source", "stats"),
    [
        ("chat", ["xp", "messages"]),
        ("work:miner", ["xp"]),
        ("admin:givexp", []),
    ],
)
async def test_only_chat_counts_as_a_message(scorebook, source, stats, xp_transaction):
    with patch("services.xp_service.db.add_xp", AsyncMock(return_value=(9, 0, False))):
        await xp_service.award(GUILD, ANN, 9, source=source)
    assert [row[2] for row in scorebook.added] == stats
    assert all(row[-1] is xp_transaction for row in scorebook.added)


@pytest.mark.asyncio
async def test_a_bet_is_not_earned_and_a_shift_is(scorebook, xp_transaction):
    with patch("services.economy_service.db.credit_coins", AsyncMock(return_value=5)), patch(
        "services.economy_service.db.insert_economy_audit",
        AsyncMock(),
    ):
        await economy_service.credit(GUILD, ANN, 50, reason="blackjack:solo_win")
        await economy_service.credit(GUILD, ANN, 20, reason="work:miner")
    assert scorebook.added == [(GUILD, ANN, "coins", "", 20, None)]


@pytest.mark.asyncio
async def test_hidden_members_are_skipped_and_the_rest_moves_up(scorebook):
    scorebook.rows = [(ANN, 30), (BEN, 20), (CAS, 10)]
    scorebook.hidden = {ANN}
    board = get_provider("jobs")
    assert [r.user_id for r in await board.standings(_guild())] == [BEN, CAS]
    assert await board.member_rank(_guild(), CAS) == (2, "10 shifts")
    # A hidden member can still be told their own place.
    assert await board.member_rank(_guild(), ANN) == (1, "30 shifts")


@pytest.mark.asyncio
async def test_members_who_left_only_go_when_the_member_list_is_complete(scorebook):
    scorebook.rows = [(ANN, 30), (BEN, 20)]
    board = get_provider("jobs")
    complete = await board.standings(_guild(chunked=True, here=(BEN,)))
    assert [r.user_id for r in complete] == [BEN]
    unsure = await board.standings(_guild(chunked=False, here=(BEN,)))
    assert [r.user_id for r in unsure] == [ANN, BEN]


@pytest.mark.asyncio
async def test_every_category_answers_for_a_period(scorebook):
    scorebook.rows = [(ANN, 1200)]
    for name in provider_names():
        board = get_provider(name)
        if not board.stat:  # a record is not a sum: it has no periods
            assert name in ("runs", "duelruns")
            continue
        rows = await board.standings(_guild(), period=score_service.WEEK)
        assert "1,200" in rows[0].text, name
    asked = {(stat, detail) for _, stat, detail, _ in scorebook.asked}
    assert ("game_xp", "crafting") in asked
    assert ("game_xp", None) in asked


@pytest.mark.asyncio
async def test_a_small_board_reads_past_hidden_members(scorebook):
    scorebook.hidden = {ANN, BEN}
    fetch = AsyncMock(return_value=[(ANN, 9), (BEN, 8), (CAS, 7)])
    assert await score_service.top_shown(GUILD, fetch, limit=1) == [(CAS, 7)]
    fetch.assert_awaited_once_with(3)


@pytest.mark.asyncio
async def test_a_hidden_member_with_many_rows_does_not_empty_a_board(scorebook):
    # !trophies has a row per member and fish, so one member can fill the top.
    scorebook.hidden = {ANN}
    rows = [(ANN, f"fish {n}", 99 - n) for n in range(40)]
    rows += [(BEN, "pike", 5), (CAS, "carp", 4)]
    fetch = AsyncMock(side_effect=lambda limit: rows[:limit])
    assert await score_service.top_shown(GUILD, fetch) == rows[40:]
    assert await score_service.top_shown(GUILD, fetch, limit=1) == rows[40:41]


@pytest.mark.asyncio
async def test_staff_resets_also_clear_the_boards(scorebook, xp_transaction):
    with patch("services.xp_service.db.clear_xp", AsyncMock()), patch(
        "services.xp_service.bus.emit",
        AsyncMock(),
    ), patch("services.xp_service.emit_audit_action", AsyncMock()):
        await xp_service.reset(GUILD, ANN, source="admin:resetxp")
    with patch("services.mining_workflow.db.set_mining_inventory", AsyncMock()):
        await mining_workflow.admin_reset(ANN, GUILD, actor_id=BEN)
    assert scorebook.reset == [
        (GUILD, ANN, ["xp", "messages"]),
        (GUILD, ANN, ["ores"]),
    ]


@pytest.mark.asyncio
async def test_a_hidden_members_karma_place_is_only_for_themselves(scorebook):
    scorebook.hidden = {ANN}
    record = karma_service.KarmaRecord(5, 5, 0, 1)
    with patch.object(karma_service, "get_record", AsyncMock(return_value=record)):
        assert await karma_cog._record_for(GUILD, ANN, BEN) is None
        assert await karma_cog._record_for(GUILD, ANN) is None
        assert (await karma_cog._record_for(GUILD, ANN, ANN)).rank == 1


@pytest.mark.asyncio
async def test_the_spotlight_leaves_hidden_level_ups_out(scorebook, monkeypatch):
    scorebook.hidden = {ANN}
    feed = {GUILD: deque([(ANN, "ann up"), (BEN, "ben up")])}
    read = AsyncMock(return_value=None)
    monkeypatch.setattr("services.member_menu.storage.get_preference", read)
    monkeypatch.setattr(level_up_feed, "_feed", feed)
    monkeypatch.setattr(spotlight, "get_provider", lambda name: None)
    monkeypatch.setattr(
        spotlight.db,
        "get_guild_xp_totals",
        AsyncMock(return_value=(0, 0)),
        raising=False,
    )
    guild = _guild()
    guild.name, guild.member_count, guild.icon = "G", 3, None
    text = str((await spotlight._build_main_embed(guild)).to_dict())
    assert "ben up" in text
    assert "ann up" not in text
    read.assert_awaited_once_with(BEN, GUILD, "xp.level_posts")
    read.return_value = {"value": "quiet"}
    assert "ben up" not in str((await spotlight._build_main_embed(guild)).to_dict())

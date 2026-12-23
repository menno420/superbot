"""The scorebook's rules: periods, what counts, and who is left out."""

from __future__ import annotations

from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from services import economy_service, score_service, xp_service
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
async def test_only_chat_counts_as_a_message(scorebook, source, stats):
    with patch("services.xp_service.db.add_xp", AsyncMock(return_value=(9, 0, False))):
        await xp_service.award(GUILD, ANN, 9, source=source)
    assert [row[2] for row in scorebook.added] == stats


@pytest.mark.asyncio
async def test_a_bet_is_not_earned_and_a_shift_is(scorebook):
    with patch("services.economy_service.db.add_coins", AsyncMock(return_value=5)), patch(
        "services.economy_service._audit",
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
        assert board.stat, name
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

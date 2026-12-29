"""Count committed effects separately from attempts, clicks and jobs."""

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core.runtime import usage
from services import (
    game_wager_workflow,
    game_xp_service,
    quiz_service,
    reminder_service,
    treasury_service,
    usage_service,
)
from views.ai.usage import UsageView
from views.ai.usage_charts import report_card
from views.ai.usage_report import build_usage_embed


@pytest.fixture
def events(monkeypatch):
    items = []
    monkeypatch.setattr(usage, "sink", items.append)
    return items


@asynccontextmanager
async def transaction():
    yield object()


async def test_reminder_only_on_claim_and_distinct_system_scope(events, monkeypatch):
    row = dict(reminder_id=15, guild_id=7, message="never log this", user_id=556677)
    monkeypatch.setattr(
        reminder_service.reminders,
        "take_due",
        AsyncMock(side_effect=[[], [row], [], [row], [], [dict(row, reminder_id=16)], []]),
    )
    monkeypatch.setattr(
        reminder_service, "_deliver", AsyncMock(side_effect=[False, False, True])
    )
    with usage.bind(usage.discord_scope(111, 999)):
        assert await reminder_service.send_due(None) == 0
        assert not events
        assert await reminder_service.send_due(None) == 0
        assert await reminder_service.send_due(None) == 0
        assert await reminder_service.send_due(None) == 1
    assert [r.outcome for r in events] == ["unavailable", "unavailable", "ok"]
    assert events[0].event_id == events[1].event_id != events[2].event_id
    assert all(r.actor == "system" and r.guild == 7 and r.kind == "job" for r in events)
    assert "never log" not in repr(events) and "556677" not in repr(events)


async def test_transaction_only_after_successful_commit(events, monkeypatch):
    svc = treasury_service

    @asynccontextmanager
    async def rollback():
        yield object()
        assert not events
        raise RuntimeError("commit failed")

    monkeypatch.setattr(svc.db, "transaction", rollback)
    monkeypatch.setattr(svc.db, "credit_treasury", AsyncMock(return_value=100))
    monkeypatch.setattr(svc.economy_service, "debit_in_txn", AsyncMock(return_value=5))
    monkeypatch.setattr(svc.bus, "emit", AsyncMock())
    with pytest.raises(RuntimeError, match="commit failed"):
        await svc.contribute(7, 678901, 123456)
    assert not events
    monkeypatch.setattr(svc.db, "transaction", transaction)
    with usage.bind(usage.discord_scope(111, 7)):
        await svc.contribute(7, 678901, 123456)
        await svc.contribute(7, 678901, 123456)
    assert [r.feature for r in events] == ["economy.treasury.contribute"] * 2
    assert events[0].event_id != events[1].event_id and events[0].root == events[1].root
    assert "678901" not in repr(events) and "123456" not in repr(events)


async def test_consumed_escrow_and_empty_quiz_do_not_count(events, monkeypatch):
    svc = game_wager_workflow
    monkeypatch.setattr(svc.db, "transaction", transaction)
    monkeypatch.setattr(
        svc.game_state_service, "fetch_rows_for_update", AsyncMock(return_value=[])
    )
    result = await svc.settle_pvp(
        guild_id=7,
        channel_id=1,
        subsystem="duel",
        p1_id=1,
        p2_id=2,
        winner_id=1,
        reason="private",
    )
    assert not result.paid
    monkeypatch.setattr(quiz_service.pool, "transaction", transaction)
    monkeypatch.setattr(quiz_service.db, "finish", AsyncMock(side_effect=[False, True]))
    monkeypatch.setattr(quiz_service, "_write_results", AsyncMock(return_value=[]))
    await quiz_service.record_group(2345, 7, SimpleNamespace(questions=[], asked=0))
    assert not events
    await quiz_service.record_group(2345, 7, SimpleNamespace(questions=[], asked=0))
    assert [e.feature for e in events] == ["game.quiz.group"]
    usage.committed(7, "game.quiz.group", receipt=2345)
    assert events[0].event_id == events[1].event_id


async def test_award_labels_and_report_totals(events, monkeypatch):
    monkeypatch.setattr(game_xp_service.bus, "emit", AsyncMock())
    await game_xp_service.emit_award_events(
        SimpleNamespace(
            guild_id=7,
            user_id=88,
            game="user secret",
            action="private",
            amount=20,
            shared_total=50,
            leveled_up=False,
        )
    )
    assert events[0].feature == "game.xp.other" and "secret" not in repr(events)
    with usage.scheduled("roles.daily", 7):
        pass
    with pytest.raises(TimeoutError), usage.scheduled("counters.sync", 7):
        raise TimeoutError
    usage.committed(7, "game.quiz.solo", receipt=7)
    usage.committed(7, "economy.transfer")
    now = datetime.now(timezone.utc)
    report = usage_service.Report(1, now, True)
    for e in events:
        report.add(
            dict(
                kind=e.kind,
                feature=e.feature,
                outcome=e.outcome,
                first_at=now,
                last_at=now,
                n=1,
            )
        )
    assert report.activity.total() == 2 and report.activity["timeout"] == 1
    assert (
        report.games.total() == 2
        and report.economy.total() == 1
        and report.jobs.total() == 2
    )
    assert not report.tasks
    detail = "Games & economy"
    embed = build_usage_embed(report, detail)
    assert "transfer" in str(embed.to_dict())
    assert report_card(report, detail).title == detail
    for i in range(25):
        report.features[str(i)] = 1
        report.providers[str(i)] = 1
    view = UsageView(detail="Feature · stale")
    view.set_filters(report)
    assert len(view.section.options) <= 25


async def test_lost_stake_counts_once_even_without_payout(events, monkeypatch):
    svc = game_wager_workflow
    monkeypatch.setattr(svc.db, "transaction", transaction)
    rows = [{"state": {svc.STAKE_KEY: 10}}]
    monkeypatch.setattr(
        svc.game_state_service,
        "fetch_rows_for_update",
        AsyncMock(side_effect=[rows, []]),
    )
    monkeypatch.setattr(svc, "_delete_escrow_rows", AsyncMock())
    for _ in range(2):
        result = await svc.settle_solo(
            guild_id=7,
            user_id=4,
            channel_id=3,
            subsystem="test",
            gain=-10,
            reason="private",
        )
        assert not result.paid
    assert [e.feature for e in events] == ["economy.wager.loss"]


async def test_mining_after_commit_and_no_result_on_rollback(events, monkeypatch):
    from services import mining_workflow as mine

    @asynccontextmanager
    async def failing():
        yield object()
        assert not events
        raise RuntimeError("rolled back")

    monkeypatch.setattr(mine.db, "get_mining_inventory", AsyncMock(return_value={}))
    monkeypatch.setattr(mine.db, "update_mining_item", AsyncMock())
    monkeypatch.setattr(mine.character_service, "perks_of", AsyncMock(return_value={}))
    monkeypatch.setattr(mine.game_xp_service, "award", AsyncMock(return_value=None))
    monkeypatch.setattr(mine.db, "transaction", failing)
    with pytest.raises(RuntimeError, match="rolled back"):
        await mine.harvest(8, 7)
    assert not events
    monkeypatch.setattr(mine.db, "transaction", transaction)
    await mine.harvest(8, 7)
    assert [e.feature for e in events] == ["game.mining.harvest"]


async def test_farm_reports_one_collection_and_one_transaction(events, monkeypatch):
    from services import farm_workflow as farm

    monkeypatch.setattr(
        farm, "_read_farm", AsyncMock(side_effect=[(1, 0, 0, 0), (1, 3, 0, 0)])
    )
    monkeypatch.setattr(farm.character_service, "perks_of", AsyncMock(return_value={}))
    monkeypatch.setattr(farm.db, "transaction", transaction)
    monkeypatch.setattr(farm.db, "set_chicken_farm", AsyncMock())
    monkeypatch.setattr(
        farm.economy_service, "credit_in_txn", AsyncMock(return_value=6)
    )
    monkeypatch.setattr(farm.score_service, "add", AsyncMock())
    monkeypatch.setattr(farm.game_xp_service, "award", AsyncMock(return_value=None))
    monkeypatch.setattr(farm.bus, "emit", AsyncMock())
    await farm.collect(8, 7)
    assert not events
    await farm.collect(8, 7)
    assert [e.feature for e in events] == ["game.farm.collect", "economy.farm.collect"]


async def test_adventure_terminal_transition_only(events, monkeypatch):
    from services import adventure_service as adv

    game = SimpleNamespace(
        status=adv.ACTIVE,
        guild_id=7,
        state=None,
        ending=None,
        note="",
        is_open=False,
        awards=[],
    )
    monkeypatch.setattr(adv.pool, "transaction", transaction)
    for name in ("get", "players", "save"):
        monkeypatch.setattr(adv.db, name, AsyncMock())
    monkeypatch.setattr(adv, "_game", AsyncMock(return_value=game))
    for status in (adv.ACTIVE, adv.FINISHED, adv.FINISHED):
        async with adv._change(456) as (row, _conn):
            row.status = status
    assert [e.feature for e in events] == ["game.adventure.finish"]
    usage.committed(7, "game.adventure.finish", receipt=456)
    assert events[0].event_id == events[1].event_id


def test_game_breakdown_does_not_sum_overlapping_counts():
    r = usage_service.Report(1, datetime.now(timezone.utc), True)
    now = datetime.now(timezone.utc)
    for feature, count in {
        "game.mining.dig": 3,
        "game.xp.mining": 5,
        "game.fishing.cast": 2,
        "game.farm.collect": 1,
        "game.rps.pvp": 1,
        "economy.farm.collect": 1,
    }.items():
        r.add(dict(kind="task", feature=feature, outcome="ok", n=count, first_at=now, last_at=now))
    assert r.game_results.total() == 7 and r.awards.total() == 5 and not r.activity
    assert r.economy.total() == 1 and not r.tasks
    embed = build_usage_embed(r, "Games & economy")
    names = [f.name for f in embed.fields]
    assert "Game outcomes · 7" in names and "XP awards · 5" in names
    assert "Completed transactions · 1" in names
    card = report_card(r, "Games & economy")
    assert "Game outcomes" in str(card) and "XP awards" in str(card)


async def test_poker_counts_hands_instead_of_seats_or_refreshes(events):
    from views.casino.poker_table import PokerTable

    channel = SimpleNamespace(guild=SimpleNamespace(id=7))
    table = PokerTable(None, channel, 88, SimpleNamespace(id=9))
    table._broadcast = AsyncMock()
    table.game = SimpleNamespace(is_hand_over=False, hand_number=1, current_player=None)
    await table._advance_after_state_change()
    assert not events
    table.game.is_hand_over = True
    for hand in (1, 1, 2, 2):
        table.game.hand_number = hand
        await table._advance_after_state_change()
    assert [e.feature for e in events] == ["game.poker.hand"] * 2
    assert events[0].event_id != events[1].event_id

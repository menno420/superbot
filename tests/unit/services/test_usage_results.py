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
        AsyncMock(side_effect=[[], [row], [row], [dict(row, reminder_id=16)]]),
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

"""The clock without a database: how errors are read, when it stops, the off switch.

What the clock does with real rows, and that nothing goes out twice, is in
``test_scheduled_posts_integration.py`` (needs a Postgres).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import discord
import pytest

from services import automation_scheduler, scheduled_posts
from services.automation_scheduler import (
    AutomationScheduler,
    SchedulerCounters,
    _in_quiet_hours,
    _meaning,
    _refusal,
    register_diagnostics,
)
from tests.support.posts_world import FakeBot, http_error, make_guild


def _rule(**more):
    return {
        "id": 7,
        "guild_id": 1,
        "name": "x",
        "enabled": True,
        "trigger_kind": "interval",
        "trigger_config": {"interval_minutes": 5},
        "action_kind": "notify_owner",
        "action_config": {"template": "hi"},
        **more,
    }


def test_quiet_hours_simple_window():
    rule = _rule(trigger_config={"quiet_hours": [0, 23]})
    # Currently-UTC hour is in [0, 23) for almost the entire day.
    # Use a fixed hour via patching.
    with patch(
        "services.automation_scheduler._now_utc",
        return_value=datetime(2026, 5, 20, 10, 0, tzinfo=timezone.utc),
    ):
        assert _in_quiet_hours(rule) is True


def test_quiet_hours_wraparound_overnight():
    rule = _rule(trigger_config={"quiet_hours": [22, 6]})
    with patch(
        "services.automation_scheduler._now_utc",
        return_value=datetime(2026, 5, 20, 23, 0, tzinfo=timezone.utc),
    ):
        assert _in_quiet_hours(rule) is True
    with patch(
        "services.automation_scheduler._now_utc",
        return_value=datetime(2026, 5, 20, 3, 0, tzinfo=timezone.utc),
    ):
        assert _in_quiet_hours(rule) is True
    with patch(
        "services.automation_scheduler._now_utc",
        return_value=datetime(2026, 5, 20, 12, 0, tzinfo=timezone.utc),
    ):
        assert _in_quiet_hours(rule) is False


def test_quiet_hours_absent_returns_false():
    assert _in_quiet_hours(_rule()) is False


# ---------------------------------------------------------------------------
# What an error during sending means
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("error", "seconds", "meaning"),
    [
        (http_error(400), 0, "refused"),
        (http_error(403), 0, "refused"),
        (http_error(404), 0, "refused"),
        (http_error(429), 0, "not_sent"),
        (discord.RateLimited(5.0), 0, "not_sent"),
        (http_error(503), 0, "unknown"),
        (aiohttp.ServerDisconnectedError(), 0, "unknown"),
        (ConnectionResetError(), 0, "unknown"),
        (asyncio.TimeoutError(), 0, "unknown"),
        (RuntimeError("Session is closed"), 0.1, "not_sent"),
        # An earlier try may have reached Discord by now.
        (RuntimeError("Session is closed"), 1.5, "unknown"),
        (ValueError("a mistake of ours"), 0, "refused"),
        (None, 0, "refused"),
    ],
)
def test_what_an_error_means(error, seconds, meaning):
    assert _meaning(error, seconds) == meaning


def test_a_channel_that_disappears_during_sending_is_gone():
    assert _refusal(http_error(404, 10003))[0] == "channel_gone"
    assert _refusal(http_error(403))[0] == "not_allowed"
    assert _refusal(http_error(400))[0] == "failed"


# ---------------------------------------------------------------------------
# Not ready, stopping, stopped
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("state", ["not ready", "closed", "stopped", "no bot"])
async def test_the_clock_touches_nothing(state):
    bot = None if state == "no bot" else FakeBot(make_guild())
    scheduler = AutomationScheduler(bot=bot)
    if state == "not ready":
        bot.ready = False
    elif state == "closed":
        bot.closed = True
    elif state == "stopped":
        await scheduler.stop()
    with patch("services.automation_scheduler.db", new=MagicMock()) as db:
        await scheduler.tick()
    assert db.mock_calls == []


async def test_stop_does_not_wait_forever():
    scheduler = AutomationScheduler(bot=FakeBot())
    async with scheduler._hand:
        await asyncio.wait_for(scheduler.stop(wait=0.01), timeout=2)


async def test_a_message_that_never_ends_does_not_hold_up_the_others(monkeypatch):
    guild = make_guild()
    rule = _rule(guild_id=guild.id, updated_at=None, created_by=None)
    now = datetime.now(timezone.utc)
    run = {"id": 1, "rule_id": 7, "guild_id": guild.id, "scheduled_for": now}
    monkeypatch.setattr(automation_scheduler, "_SEND_SECONDS", 0.01)

    async def hangs(*_, **__):
        await asyncio.sleep(60)

    monkeypatch.setattr(automation_scheduler, "execute_rule", hangs)
    db = MagicMock(
        get_rule=AsyncMock(return_value=rule),
        begin_sending=AsyncMock(return_value=True),
        finish_run=AsyncMock(return_value=True),
    )
    monkeypatch.setattr(automation_scheduler, "db", db)
    await asyncio.wait_for(AutomationScheduler(bot=FakeBot(guild))._send(run), 5)
    assert db.finish_run.await_args.kwargs["status"] == "unknown"


def test_clock_state(monkeypatch):
    monkeypatch.setattr(automation_scheduler, "_INSTANCE", None)
    assert scheduled_posts.clock_state() == "off"
    clock = AutomationScheduler()
    monkeypatch.setattr(automation_scheduler, "_INSTANCE", clock)
    assert scheduled_posts.clock_state() == "off"
    now = datetime.now(timezone.utc)
    clock.started_at = now - timedelta(days=1)
    clock.counters.last_poll_at = now
    assert scheduled_posts.clock_state() == "running"
    clock.counters.last_poll_at = now - timedelta(minutes=4)
    assert scheduled_posts.clock_state() == "stuck"


# ---------------------------------------------------------------------------
# Counters + diagnostics
# ---------------------------------------------------------------------------


def test_counters_snapshot_serialises_datetimes():
    counters = SchedulerCounters(
        polls=3,
        last_poll_at=datetime(2026, 5, 20, 10, 0, tzinfo=timezone.utc),
    )
    snap = counters.snapshot()
    assert snap["polls"] == 3
    assert isinstance(snap["last_poll_at"], str)


def test_register_diagnostics_calls_diagnostics_service():
    from services import automation_scheduler as mod

    with (
        patch.object(mod, "_INSTANCE", AutomationScheduler()),
        patch("services.diagnostics_service.register") as reg_mock,
    ):
        register_diagnostics()
    reg_mock.assert_called_once()
    args = reg_mock.call_args.args
    assert args[0] == "automation_scheduler"


# ---------------------------------------------------------------------------
# spawn_scheduler env-flag gate
# ---------------------------------------------------------------------------


def test_spawn_scheduler_skips_when_env_flag_disabled(monkeypatch):
    """AUTOMATION_SCHEDULER_ENABLED defaults to false → spawn returns None
    and never enters the supervised tasks layer."""
    from services import automation_scheduler as mod

    monkeypatch.delenv("AUTOMATION_SCHEDULER_ENABLED", raising=False)
    with patch("core.runtime.tasks.spawn") as spawn_mock:
        result = mod.spawn_scheduler(bot=None)
    assert result is None
    spawn_mock.assert_not_called()


def test_spawn_scheduler_skips_when_env_flag_explicitly_false(monkeypatch):
    from services import automation_scheduler as mod

    monkeypatch.setenv("AUTOMATION_SCHEDULER_ENABLED", "false")
    with patch("core.runtime.tasks.spawn") as spawn_mock:
        result = mod.spawn_scheduler(bot=None)
    assert result is None
    spawn_mock.assert_not_called()


async def _check_scheduler(monkeypatch, *, force=False):
    from core.runtime import tasks
    from services import automation_scheduler as mod

    clock = AutomationScheduler()
    monkeypatch.setattr(mod, "_INSTANCE", clock)
    with patch.object(tasks, "spawn", wraps=tasks.spawn) as spawn_mock:
        result = mod.spawn_scheduler(bot=None, force=force)
    try:
        spawn_mock.assert_called_once()
        assert spawn_mock.call_args.args[0] == "automation_scheduler"
        assert result in tasks.active()
        assert result.get_coro() is spawn_mock.call_args.args[1]
        await asyncio.sleep(0)
        assert clock.counters.polls == 1
    finally:
        await mod.stop_clock()
        await asyncio.wait_for(result, timeout=1)
    assert result not in tasks.active()
    assert mod.last_sign_of_life() is None


async def test_spawn_scheduler_runs_when_env_flag_true(monkeypatch):
    monkeypatch.setenv("AUTOMATION_SCHEDULER_ENABLED", "true")
    await _check_scheduler(monkeypatch)


async def test_spawn_scheduler_force_bypasses_env_flag(monkeypatch):
    monkeypatch.delenv("AUTOMATION_SCHEDULER_ENABLED", raising=False)
    await _check_scheduler(monkeypatch, force=True)


@pytest.mark.parametrize("kind", ["assign_role", "remove_role"])
async def test_delayed_role_run_rejects_rejoin_before_dispatch(monkeypatch, kind):
    guild = make_guild()
    now = datetime.now(timezone.utc)
    due = now - timedelta(seconds=1)
    rule = _rule(
        guild_id=guild.id, action_kind=kind, action_config={"role_id": 300},
        trigger_config={"interval_minutes": 5, "member_id": 555}, updated_at=due,
    )
    run = {"id": 1, "rule_id": 7, "guild_id": guild.id, "scheduled_for": due}
    member = MagicMock(id=555, joined_at=now, guild=guild)
    monkeypatch.setattr(guild, "get_member", MagicMock(return_value=member), raising=False)
    monkeypatch.setattr(guild, "fetch_member", AsyncMock(), raising=False)
    db = MagicMock(get_rule=AsyncMock(return_value=rule), begin_sending=AsyncMock(return_value=True))
    monkeypatch.setattr(automation_scheduler, "db", db)
    scheduler = AutomationScheduler(bot=FakeBot(guild))
    failed = AsyncMock()
    monkeypatch.setattr(AutomationScheduler, "_failed", failed)
    await scheduler._send(run)
    db.begin_sending.assert_awaited_once()
    failed.assert_awaited_once()
    assert "Manage Roles" in failed.await_args.args[-1]
    assert "original membership" in failed.await_args.kwargs["error"]
    guild.get_member.assert_called_once_with(555)
    guild.fetch_member.assert_not_awaited()

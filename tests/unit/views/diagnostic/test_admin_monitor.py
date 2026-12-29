"""The monitor is opt-in. Test permission drift and restart-safe delivery offline."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

import config
from services import admin_monitor as service
from services.health_contracts import (
    FindingSeverity,
    HealthSnapshot,
    OperationalHealthFinding,
    SnapshotStatus,
    SubsystemHealth,
)
from services.usage_service import Report
from views.diagnostic import monitor

pytestmark = pytest.mark.asyncio


@pytest.fixture
def channel(monkeypatch):
    monkeypatch.setattr(config, "is_platform_owner", lambda user: user == 1)
    c = MagicMock(spec=discord.TextChannel)
    c.id, c.name = 100, service.CHANNEL
    c.is_news.return_value = False
    c.guild.owner_id, c.guild.me.id = 1, 2
    c.guild.unavailable, c.guild.chunked = False, True
    c.members = [SimpleNamespace(id=1), c.guild.me]
    c.overwrites_for.return_value.view_channel = False
    c.permissions_for.return_value = discord.Permissions.all()
    hook = MagicMock(spec=discord.Webhook)
    hook.id, hook.channel_id, hook.user.id = 3, 100, 2
    hook.name = "SuperBot monitor · 100"
    hook.token = "do-not-print"
    c.webhooks.return_value = [hook]
    c.create_webhook.return_value = hook
    c.history.return_value.__aiter__.return_value = []
    return c


def reading(status=SnapshotStatus.HEALTHY):
    now = discord.utils.utcnow()
    db = SubsystemHealth("database", status, "private details", now)
    health = HealthSnapshot("id", now, "summary", status, "private details", (db,), ())
    usage = Report(1, now, False)
    usage.activity["ok"] = 42
    usage.features["private details"] = 42
    return service.Reading(health, usage, "AI on")


async def test_a_failed_consistency_check_is_named_without_its_details():
    now = discord.utils.utcnow()
    finding = OperationalHealthFinding(
        "consistency.blocking:config_arbitration",
        FindingSeverity.WARNING,
        "consistency.blocking_section",
        "private details",
    )
    for status, expected in (
        (SnapshotStatus.DEGRADED, "Consistency (config arbitration)"),
        (SnapshotStatus.HEALTHY, "Consistency"),
    ):
        section = SubsystemHealth(
            "consistency", status, "private details", now, (finding,)
        )
        health = HealthSnapshot("id", now, "summary", status, "x", (section,), ())
        checks = monitor.dashboard(service.Reading(health, None, "AI on")).fields[0]
        assert checks.value.endswith(expected)
        assert "private details" not in checks.value


async def test_only_explicit_owner_can_create(channel):
    channel.webhooks.return_value = []
    assert await service.binding(channel) is None
    assert await service.binding(channel, actor=99) is None
    channel.create_webhook.assert_not_awaited()
    assert await service.binding(channel, actor=1)
    channel.create_webhook.assert_awaited_once()


@pytest.mark.parametrize(
    "reason",
    [
        "public",
        "unverified",
        "extra",
        "name",
        "owner",
        "permissions",
        "other hook",
        "moved",
    ],
)
async def test_fail_closed(channel, reason):
    if reason == "public":
        channel.overwrites_for.return_value.view_channel = None
    elif reason == "unverified":
        channel.guild.chunked = False
    elif reason == "extra":
        channel.members.append(SimpleNamespace(id=4))
    elif reason == "name":
        channel.name = "general"
    elif reason == "owner":
        channel.guild.owner_id = 99
    elif reason == "permissions":
        channel.permissions_for.return_value.manage_webhooks = False
    elif reason == "other hook":
        channel.webhooks.return_value[0].user = SimpleNamespace(id=99)
    elif reason == "moved":
        channel.webhooks.return_value[0].channel_id = 99
    assert await service.binding(channel, actor=1) is None
    channel.create_webhook.assert_not_awaited()


async def test_resume_edit_alert_recover_and_clear_attachment(channel, monkeypatch):
    hook = channel.webhooks.return_value[0]
    healthy = reading()
    failed = reading(SnapshotStatus.CRITICAL)
    changed = service.Reading(healthy.health, healthy.usage, "AI off")
    monkeypatch.setattr(
        service,
        "collect",
        AsyncMock(side_effect=[healthy, healthy, failed, healthy, changed]),
    )
    monkeypatch.setattr(
        monitor,
        "render_chart",
        AsyncMock(side_effect=[b"png", RuntimeError(), None, None, None]),
    )
    assert await monitor.refresh(None, channel)
    sent = hook.send.await_args.kwargs
    assert "private details" not in str(sent["embed"].to_dict())
    assert sent["files"] and not sent["allowed_mentions"].everyone

    def resume():
        old = hook.send.await_args.kwargs["embed"]
        channel.history.return_value.__aiter__.return_value = [
            SimpleNamespace(webhook_id=99),
            SimpleNamespace(
                webhook_id=3, id=71, embeds=[discord.Embed.from_dict(old.to_dict())]
            ),
        ]

    resume()
    healthy.usage.activity["ok"] += 1
    await monitor.refresh(None, channel)
    hook.edit_message.assert_awaited_once()
    assert hook.edit_message.await_args.args == (71,)
    assert hook.edit_message.await_args.kwargs["attachments"] == []
    for expected in ["Critical", "Healthy", "Healthy"]:
        await monitor.refresh(None, channel)
        assert hook.send.await_args.kwargs["embed"].title.endswith(expected)
        resume()
    assert hook.send.await_count == 4


async def test_access_revoked_while_reading(channel, monkeypatch):
    async def change(*args):
        channel.members.append(SimpleNamespace(id=3))
        return service.Reading(None, None, "test")

    monkeypatch.setattr(service, "collect", change)
    assert not await monitor.refresh(None, channel)
    channel.webhooks.return_value[0].send.assert_not_awaited()


async def test_meter_failure_keeps_health_without_leaking_error(
    channel, monkeypatch, caplog
):
    snapshot = AsyncMock(return_value=reading().health)
    meter = AsyncMock(side_effect=RuntimeError("do-not-print"))
    monkeypatch.setattr(service.health_snapshot_service, "collect_snapshot", snapshot)
    monkeypatch.setattr(service.usage_service, "overview", meter)
    with pytest.raises(PermissionError):
        await service.collect(None, 42)
    result = monitor.dashboard(await service.collect(None, 1))
    assert "Meter unavailable" in str(result.to_dict())
    assert result.title.endswith("Degraded")
    assert "Database" in result.fields[0].value
    assert "do-not-print" not in str(result.to_dict()) + caplog.text
    meter.assert_awaited_once_with(1)
    assert snapshot.await_args.args[0].include_fresh_consistency


async def test_clock_isolates_failed_iteration(channel, monkeypatch):
    bot = MagicMock()
    bot.wait_until_ready = AsyncMock()
    bot.is_closed.side_effect = [False, False, True]
    bot.guilds = [channel.guild]
    channel.guild.text_channels = [channel]
    tick = AsyncMock(side_effect=[RuntimeError(), True])
    monkeypatch.setattr(monitor, "refresh", tick)
    monkeypatch.setattr(monitor.asyncio, "sleep", AsyncMock())
    await monitor.clock(bot)
    assert tick.await_count == 2


async def test_slash_only_offers_button_to_server_owner_in_monitor(channel):
    from cogs.diagnostic_cog import DiagnosticCog

    interaction = MagicMock()
    interaction.guild = channel.guild
    interaction.channel = channel
    interaction.response.send_message = AsyncMock()
    cog = DiagnosticCog(MagicMock())
    for user, expected in ((1, True), (99, False)):
        interaction.user.id = user
        await cog.platform_slash.callback(cog, interaction)
        kwargs = interaction.response.send_message.await_args.kwargs
        assert kwargs["ephemeral"]
        assert (
            any(isinstance(c, monitor.MonitorButton) for c in kwargs["view"].children)
            == expected
        )


async def test_rejected_upload_retries_without_image(channel, monkeypatch):
    hook = channel.webhooks.return_value[0]
    hook.send.side_effect = [
        discord.HTTPException(SimpleNamespace(status=413, reason="Large"), "image"),
        None,
    ]
    monkeypatch.setattr(service, "collect", AsyncMock(return_value=reading()))
    monkeypatch.setattr(monitor, "render_chart", AsyncMock(return_value=b"png"))
    assert await monitor.refresh(None, channel)
    assert hook.send.await_count == 2
    assert not hook.send.await_args.kwargs["files"]
    assert not hook.send.await_args.kwargs["embed"].image.url


async def test_daily_archive_and_live_board_resume_without_duplicates(
    channel, monkeypatch
):
    from datetime import datetime, timedelta, timezone

    now = datetime(2026, 12, 25, 0, 10, tzinfo=timezone.utc)
    monkeypatch.setattr(discord.utils, "utcnow", lambda: now)
    hook = channel.webhooks.return_value[0]
    hook.created_at = now - timedelta(hours=5)
    live = reading()
    yesterday = Report(1, now.replace(minute=0) - timedelta(days=1), False)
    prior = Report(1, yesterday.start - timedelta(days=1), False)
    yesterday.activity["ok"] = 10
    yesterday.first = yesterday.last = yesterday.start
    prior.first = prior.start
    prior.activity["ok"] = 8
    pair = AsyncMock(return_value=(yesterday, prior))
    monkeypatch.setattr(service, "daily_pair", pair)
    monkeypatch.setattr(service, "collect", AsyncMock(return_value=live))
    monkeypatch.setattr(monitor, "render_chart", AsyncMock(return_value=None))
    assert await monitor.refresh(None, channel)
    assert hook.send.await_count == 2
    archive, board = [c.kwargs["embed"] for c in hook.send.await_args_list]
    assert "2026-12-24" in archive.title and "+2 actions" in archive.description
    assert "Healthy" in board.title
    channel.history.return_value.__aiter__.return_value = [
        SimpleNamespace(webhook_id=3, id=5, embeds=[board]),
        SimpleNamespace(webhook_id=3, id=4, embeds=[archive]),
    ]
    assert await monitor.refresh(None, channel)
    pair.assert_awaited_once_with(1, now.replace(minute=0))
    assert hook.send.await_count == 2
    hook.edit_message.assert_awaited_once()


async def test_audit_metadata_only(channel, monkeypatch):
    bot = SimpleNamespace(guilds=[SimpleNamespace(id=12, name="QA")])
    query = AsyncMock(
        return_value=[
            dict(
                name="level",
                at=discord.utils.utcnow(),
                guild_id=12,
                subsystem="log",
                actor_type="admin",
                new_value_raw="private",
                actor_id=434343,
            )
        ]
    )
    monkeypatch.setattr(service.settings_audit, "recent_metadata", query)
    with pytest.raises(PermissionError):
        await service.recent_changes(bot, 99)
    changes = await service.recent_changes(bot, 1)
    query.assert_awaited_once_with([12, 0])
    assert "QA" in changes[0] and "log.level" in changes[0]
    assert "private" not in changes[0] and "434343" not in changes[0]


async def test_costs_only_known_complete_groups_and_closed_day(channel, monkeypatch):
    from datetime import datetime, timezone
    from services import usage_service

    end = datetime(2026, 12, 24, tzinfo=timezone.utc)
    row = dict(
        kind="provider",
        feature="text.general",
        outcome="ok",
        provider="openai",
        model="gpt-4o-mini",
        n=1,
        first_at=end,
        last_at=end,
        slowest_ms=None,
        tenths=None,
        incomplete=0,
        fresh=100,
        cached=100,
        written=None,
        output=50,
        input_total=200,
    )
    summary = AsyncMock(
        return_value=[
            row,
            dict(row, model="unknown"),
            dict(row, incomplete=1, cached=None),
            dict(
                row,
                provider="anthropic",
                model="claude-haiku-4-5",
                written=50,
                input_total=250,
            ),
        ]
    )
    monkeypatch.setattr(usage_service.db, "summary", summary)
    monkeypatch.setattr(
        usage_service.db,
        "reservations",
        AsyncMock(return_value={"images": 2, "tenths": 150}),
    )
    with pytest.raises(PermissionError):
        await usage_service.closed_day(99, end)
    report = await usage_service.closed_day(1, end)
    assert report.budget is None
    assert report.start.day == 23
    summary.assert_awaited_once_with(report.start, end, None)
    assert report.estimated_nano_usd == 52500 + 422500
    assert "2/4" in monitor.cost_label(report)
    assert "15.0 neurons" in monitor.daily_embed(report).fields[0].value


async def test_workers_and_schedule_probes_are_bounded_and_recover(monkeypatch):
    from dataclasses import replace
    from datetime import timedelta

    from services.counter_service import GuildSyncBackoff

    now = discord.utils.utcnow()
    workers = [MagicMock() for _ in service._WORKERS]
    for task, name in zip(workers, service._WORKERS, strict=True):
        task.get_name.return_value = name
    monkeypatch.setattr(service.tasks, "active", lambda: workers)
    bot = MagicMock()
    cogs = {}
    for cog, attr, _ in service._LOOPS:
        loop = MagicMock()
        loop.failed.return_value = False
        loop.is_running.return_value = True
        loop.next_iteration = now
        cogs[cog] = SimpleNamespace(**{attr: loop})
    bot.get_cog.side_effect = cogs.get
    base = reading()

    def board():
        return monitor.dashboard(
            replace(base, background_issues=service.background(bot, now))
        )

    healthy = board()
    assert healthy.title.endswith("Healthy")
    assert "delivery unverified" in str(healthy.to_dict())
    backoff = GuildSyncBackoff()
    cogs["CountersCog"]._backoff = backoff
    bot.guilds = [SimpleNamespace(id=12345)]
    backoff.record_failure(12345)
    assert monitor._state(board()) == monitor._state(healthy)
    backoff.record_failure(12345)
    repeated = board()
    assert "automatic backoff" in str(repeated.to_dict())
    assert "12345" not in str(repeated.to_dict())
    backoff.record_failure(12345)
    assert monitor._state(board()) == monitor._state(repeated)
    assert not backoff.should_attempt(12345)
    backoff.record_success(12345)
    assert monitor._state(board()) == monitor._state(healthy)
    workers[0].get_name.return_value = "private:12345"
    workers.append(workers[2])
    cogs["UtilityCog"]._reminder_loop.next_iteration = now - timedelta(seconds=601)
    cogs["CountersCog"]._counter_sync_loop.failed.return_value = True
    cogs["RoleCog"].role_check.is_running.return_value = False
    role = cogs.pop("RoleGrantsCog")
    failed = board()
    assert failed.title.endswith("Degraded")
    text = str(failed.to_dict())
    assert "private" not in text
    for issue in (
        "Runtime lock · missing",
        "Usage writer · duplicate",
        "Reminders · over 10 min late",
        "Counters · failed",
        "Daily roles · stopped",
        "Role expiry · unknown",
    ):
        assert issue in text
    assert monitor._state(failed) == monitor._state(board())
    workers.pop()
    workers[0].get_name.return_value = "runtime_lock_heartbeat"
    cogs["UtilityCog"]._reminder_loop.next_iteration = now
    cogs["CountersCog"]._counter_sync_loop.failed.return_value = False
    cogs["RoleCog"].role_check.is_running.return_value = True
    cogs["RoleGrantsCog"] = role
    assert monitor._state(healthy) == monitor._state(board()) != monitor._state(failed)


async def test_stale_disabled_idle_and_partial_are_not_live_success():
    from dataclasses import replace
    from datetime import timedelta

    base = reading()
    for facts, expected in [
        ({"enabled": False}, "Disabled"),
        ({"enabled": True, "requests_observed": 0}, "availability unknown"),
        ({"enabled": True, "requests_observed": 1}, "provider untested"),
    ]:
        ai = replace(base.health.subsystems[0], name="ai", facts=facts)
        health = replace(base.health, subsystems=(ai,))
        assert (
            expected in monitor.dashboard(replace(base, health=health)).fields[0].value
        )
    stale = replace(
        base.health, generated_at=base.health.generated_at - timedelta(minutes=11)
    )
    board = monitor.dashboard(replace(base, health=stale))
    assert "stale" in board.fields[0].value and "Healthy" not in str(board.to_dict())
    partial = replace(base.health, partial=True)
    assert monitor.dashboard(replace(base, health=partial)).title.endswith("Unknown")
    assert monitor.dashboard(replace(base, health=None)).title.endswith("Unknown")


async def test_writer_delay_transitions_and_job_history_are_separate():
    base = reading()
    healthy = monitor._state(monitor.dashboard(base))
    base.usage.lag = 30
    delayed = monitor._state(monitor.dashboard(base))
    assert delayed != healthy
    base.usage.lag = 130
    base.usage.failures = 5
    base.usage.jobs.update({"private · unavailable": 3, "private · error": 2})
    board = monitor.dashboard(base)
    assert monitor._state(board) == delayed
    assert "3 unavailable" in str(board.to_dict()) and "private" not in str(
        board.to_dict()
    )
    assert "2 error" in monitor.daily_embed(base.usage).description
    base.usage.lag = 0
    assert monitor._state(monitor.dashboard(base)) == healthy
    base.usage.meter_available = False
    critical = reading(SnapshotStatus.CRITICAL)
    critical.usage.meter_available = False
    assert monitor.dashboard(critical).title.endswith("Critical")


async def test_loop_bindings_match_discord_cogs():
    from discord.ext.tasks import Loop

    from cogs.counters_cog import CountersCog
    from cogs.role_cog import RoleCog
    from cogs.role_grants_cog import RoleGrantsCog
    from cogs.utility_cog import UtilityCog

    cogs = {
        cls.__cog_name__: cls
        for cls in (CountersCog, RoleCog, RoleGrantsCog, UtilityCog)
    }
    for cog, attr, _ in service._LOOPS:
        assert isinstance(getattr(cogs[cog], attr), Loop)

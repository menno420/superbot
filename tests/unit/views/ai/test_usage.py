from datetime import datetime, timezone
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest

from cogs.ai_cog import AICog
from core.runtime.ai import image_budget
from services import usage_service as service
from views.ai import usage as ui
from views.ai.panel import AIPanelView


def event(user=7):
    return NS(
        user=NS(id=user),
        guild_id=112,
        response=NS(
            is_done=Mock(return_value=False),
            send_message=AsyncMock(),
            defer=AsyncMock(),
        ),
        edit_original_response=AsyncMock(),
    )


@pytest.fixture
def reads(monkeypatch):
    monkeypatch.setattr(ui.config, "is_platform_owner", lambda uid: uid == 7)
    query = AsyncMock(return_value=[])
    monkeypatch.setattr(service.db, "summary", query)
    monkeypatch.setattr(
        service.db,
        "reservations",
        AsyncMock(return_value={"images": 3, "tenths": 1728}),
    )
    monkeypatch.setattr(
        service.ai_gateway,
        "image_usage_report",
        AsyncMock(
            return_value=service.ai_gateway.ImageUsageReport(
                image_budget.current(), 173, 173, 0, 3, 2000, 22
            )
        ),
    )
    return query


async def test_nonowners_blocked_including_direct_callbacks_and_services(reads):
    for callback in (
        ui.open_usage,
        ui.UsageView().here.callback,
        ui.UsageView().mode.callback,
        ui.UsageView().reload_data.callback,
        ui.UsageView().budget.callback,
        AIPanelView().usage_btn.callback,
    ):
        request = event(8)
        await callback(request)
        assert request.response.send_message.await_args.kwargs["ephemeral"]
        request.edit_original_response.assert_not_awaited()
    with pytest.raises(PermissionError):
        await service.overview(8, 30, 999)
    reads.assert_not_awaited()


async def test_owner_private_server_filter_and_independent_ledger(reads):
    request = event()
    await ui.open_usage(request)
    request.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    view = request.edit_original_response.await_args.kwargs["view"]
    await view.here.callback(request)
    assert reads.await_args.args[-1] == 112
    view = request.edit_original_response.await_args.kwargs["view"]
    await view.week.callback(request)
    start, end, guild = reads.await_args.args
    assert start.hour == 0 and (end.date() - start.date()).days == 6 and guild == 112
    reads.side_effect = RuntimeError("secret")
    await view.month.callback(request)
    content = str(request.edit_original_response.await_args.kwargs["embed"].to_dict())
    assert (
        "secret" not in content
        and "history unavailable" in content
        and "172.8" in content
    )
    with pytest.raises(ValueError):
        await service.overview(7, 31)


async def test_member_self_only(reads, monkeypatch):
    personal = AsyncMock(return_value=3)
    monkeypatch.setattr(service.db, "member_images", personal)
    request = event(8)
    cmd = AICog.imagine_app_group.get_command("usage")
    await cmd.callback(None, request)
    request.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    personal.assert_awaited_once_with(8)
    reads.assert_not_awaited()
    content = request.edit_original_response.await_args.kwargs["content"]
    assert "3 of 10" in content and "neurons" not in content
    assert "7 image attempts left today" in content
    assert "00:00 UTC" in content
    files = request.edit_original_response.await_args.kwargs["attachments"]
    assert len(files) == 1
    assert "neurons" not in files[0].description


async def test_switching_pages_replaces_image_and_text_mode_sticks(reads):
    request = event()
    await ui.open_usage(request)
    result = request.edit_original_response.await_args.kwargs
    assert len(result["attachments"]) == 1
    assert result["embed"] is None
    await result["view"].mode.callback(request)
    text = request.edit_original_response.await_args.kwargs
    assert text["attachments"] == []
    assert text["embed"].title.endswith("SuperBot usage")
    assert text["view"].mode.label == "Show chart"
    await text["view"].week.callback(request)
    week = request.edit_original_response.await_args.kwargs
    assert week["attachments"] == []
    await week["view"].mode.callback(request)
    chart = request.edit_original_response.await_args.kwargs
    assert len(chart["attachments"]) == 1
    assert chart["attachments"][0] is not result["attachments"][0]
    assert chart["view"].days == 7
    assert chart["view"].mode.label == "Text report"


@pytest.mark.parametrize(
    ("used", "limit", "text"),
    [
        (9, 10, "1 image attempt left"),
        (11, 10, "0 image attempts left"),
        (0, 0, "requests are disabled"),
    ],
)
async def test_member_boundaries(monkeypatch, used, limit, text):
    monkeypatch.setattr(
        service, "personal_limit", AsyncMock(return_value=(used, limit))
    )
    request = event(8)
    await ui.open_member_usage(request)
    assert text in request.edit_original_response.await_args.kwargs["content"]


async def test_refresh_keeps_scope_period_and_filter_even_when_empty(reads):
    view = ui.UsageView(7, True, "Feature · media.purge")
    request = event()
    await view.reload_data.callback(request)
    start, end, guild = reads.await_args.args
    assert (end.date() - start.date()).days == 6
    assert guild == 112
    result = request.edit_original_response.await_args.kwargs
    new = result["view"]
    assert new.week.style == ui.discord.ButtonStyle.primary
    assert new.here.label == "All servers"
    assert "This server" in result["attachments"][0].description
    assert "No records for this selection" in result["content"]
    active = [o for o in new.section.options if o.default]
    assert [(o.label, o.value) for o in active] == [
        ("Feature · Media cleanup", "Feature · media.purge")
    ]
    assert {option.label for option in ui.UsageView().section.options} == {
        "Overview",
        "Activity",
        "Providers",
        "Images",
        "Meter health",
        "Games & economy",
    }


async def test_busy_report_fits_discord_and_keeps_complete_lines(reads):
    report = await service.overview(7)
    for i in range(40):
        report.providers[f"provider{i}"] = 1
        report.features["x" * 75 + str(i)] = 1
        report.attempts[f"image.quick · gpt-{'x' * 64} · error{i}"] = 1
    view = ui.UsageView(detail="Feature · media.purge")
    view.set_filters(report)
    assert len(view.section.options) <= 25
    assert all(
        len(o.label) <= 100 and len(o.value) <= 100 for o in view.section.options
    )
    for detail in ("Images", "Providers"):
        embed = ui.build_usage_embed(report, detail)
        assert len(embed) < 6000
        assert all(len(f.value) <= 1024 for f in embed.fields)
        assert any("of 40 entries" in f.value for f in embed.fields)


async def test_overview_highlights_issues_and_separates_health(reads):
    report = await service.overview(7)
    report.start = datetime(2026, 12, 31, tzinfo=timezone.utc)
    report.kinds.update(command=1, job=2)
    report.features.update({"ai usage": 1, "media.purge": 2})
    report.activity.update(ok=3)
    report.providers.update(btd6=123)
    report.outcomes.update(ok=121, timeout=2)
    report.failures = 1
    report.pending = 7
    report.peak_rss = 10 * 1048576
    main = ui.build_usage_embed(report)
    text = "\n".join(f"{f.name} {f.value}" for f in main.fields)
    assert "3 actions" in text
    assert "**1** command  ·  **2** background jobs" in text
    assert "Media cleanup" in text
    assert "123 calls to BTD6" in text
    assert "⚠️ **2** timed out" in text
    assert "Meter health" in text
    assert "queued" not in text
    assert "MiB" not in text
    assert "left today" in text
    assert text.count("01 Jan") == 1
    health = ui.build_usage_embed(report, "Meter health")
    metrics = "\n".join(f.value for f in health.fields)
    assert "**7** queued" in metrics
    assert "**1** write error" in metrics
    assert "10.0 MiB" in metrics


async def test_distinguishes_empty_history_zero_tokens_and_missing_data(reads):
    report = await service.overview(7)
    empty = ui.build_usage_embed(report)
    assert "No meter records" in empty.footer.text
    assert any("No external calls" in field.value for field in empty.fields)
    report.tokens = {"output": 0}
    report.text_calls = report.incomplete = 1
    tokens = ui.build_usage_embed(report, "Providers").fields[-1].value
    assert "Input —" in tokens
    assert "Output **0**" in tokens
    assert "Partial data" in tokens


async def test_totals_do_not_mix_units_and_retries(reads):
    now = datetime(2026, 12, 31, tzinfo=timezone.utc)

    def row(kind, name, n, **kw):
        base = dict(
            kind=kind,
            feature=name,
            outcome="ok",
            n=n,
            first_at=now,
            last_at=now,
            fresh=None,
            cached=None,
            written=None,
            output=None,
            input_total=None,
            incomplete=0,
            tenths=None,
            provider="",
            model="",
            slowest_ms=None,
        )
        return {**base, **kw}

    reads.return_value = [
        row("command", "imagine quick", 1),
        row("job", "automation.run", 1, outcome="error"),
        row(
            "provider",
            "text.general",
            2,
            provider="openai",
            cached=7,
            fresh=11,
            output=5,
            incomplete=1,
        ),
        row("provider", "image.quick", 1, provider="cloudflare", tenths=576),
        row("delivery", "image.quick", 1, outcome="error"),
        row("task", "image.manual.quick", 1),
    ]
    report = await service.overview(7)
    assert report.activity.total() == 2 and report.providers.total() == 3
    assert report.tenths == 576 and report.tokens == {
        "fresh": 11,
        "cached": 7,
        "output": 5,
    }
    assert report.incomplete == 1 and report.images.total() == 1
    for detail in ("Overview", "Activity", "Providers", "Images"):
        embed = ui.build_usage_embed(report, detail)
        assert len(embed) < 6000 and all(
            len(f.value) <= 1024 and len(f.name) <= 256 for f in embed.fields
        )


def test_week_distinguishes_empty_dates_from_observed_zero_and_open_day():
    from views.ai.usage_report import chart_caption

    r = service.Report(7, datetime(2026, 12, 25, tzinfo=timezone.utc), False)
    r.timeline[0] = service.Interval(0, 0, 123, 1)
    r.timeline[6] = service.Interval(4, 2, None, None)
    r.jobs["reminder.deliver · unavailable"] = 2
    text = str(ui.build_usage_embed(r, "Activity").to_dict())
    assert "25 Dec**  0 actions" in text
    assert "26 Dec**  no records" in text
    assert "31 Dec**  4 actions · 2 calls · so far" in text
    assert "2 unavailable" in chart_caption(r, "Activity")
    r.meter_available = False
    assert "records unavailable" in chart_caption(r, "Activity")
    assert "Daily records" not in str(ui.build_usage_embed(r, "Activity").to_dict())

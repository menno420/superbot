"""Private chart contract. No rendering, API or database credentials needed from a user."""

from collections import Counter
from datetime import datetime, timezone
from io import BytesIO
from unittest.mock import AsyncMock

import discord
import pytest
from PIL import Image

from core.runtime.ai import image_budget
from services.ai_gateway import ImageUsageReport
from services.usage_service import Interval, Report
from utils import usage_card
from views.ai import usage_charts as charts
from views.ai import usage_delivery as delivery
from views.ai.usage_report import SECTIONS, chart_caption


def sample(days=1, local=False):
    r = Report(days, datetime(2026, 12, 1, tzinfo=timezone.utc), local)
    r.timeline = {0: Interval(3, 10, 1048576, 0), 2: Interval(0, 8, 2097152, None)}
    r.activity.update(ok=2, error=1)
    r.features.update({"media.purge": 2, "ai usage": 1})
    r.kinds.update(command=1, job=2)
    r.providers.update(openai=18)
    r.outcomes.update(ok=13, timeout=2, error=1, blocked=2)
    r.breakdowns["Feature · media.purge"] = Counter(ok=1, error=1)
    r.breakdowns["Provider · openai"] = Counter(
        {
            "text.general · gpt-4o · ok": 13,
            "moderation.prompt · omni-moderation-latest · blocked": 2,
            "text.general · gpt-4o · error": 1,
            "text.general · gpt-4o · timeout": 2,
        }
    )
    r.attempts.update(r.breakdowns["Provider · openai"])
    r.images.update({"delivery · image.quick · ok": 1})
    r.reservations = {"images": 10, "tenths": 5760}
    r.budget = ImageUsageReport(image_budget.current(), 900, 810, 90, 10, 2000, 22)
    return r


def test_observed_times_only_utc_and_no_interpolation():
    today = sample()
    plot = charts.report_card(today, "Activity").top.trend
    assert plot.points == (3, None, 0)
    assert (plot.start, plot.end) == ("00:00", "00:30")
    week = sample(7, True)
    card = charts.report_card(week, "Providers")
    assert "This server" in card.subtitle
    assert card.top.trend.points == (10, None, 8)
    assert card.top.trend.end == "03 Dec"
    assert charts.report_card(week, "Meter health").top.trend is None
    health = charts.report_card(today, "Meter health")
    assert health.top.trend.points == (1, None, 2)
    assert health.bottom.trend.points == (0,)


def test_values_are_independent_and_the_ring_accounts_for_all_calls():
    r = sample(30, True)
    overview = charts.report_card(r, "Overview")
    assert overview.top.title == "3 actions"
    assert overview.dial.title == "18 provider calls"
    assert overview.dial.value == "72%"
    assert sum(row.fraction for row in overview.dial.legend) == pytest.approx(1)
    assert overview.dial.legend[-1].label == "Other"
    assert overview.bottom.rows[0].value == "10%"
    assert overview.bottom.hint == "Bot-wide"
    assert charts.report_card(r, "Feature · media.purge").dial.value == "50%"
    provider = charts.report_card(r, "Provider · openai")
    assert provider.bottom.rows[0].label == "gpt-4o"
    assert provider.bottom.rows[0].value == "16"
    images = charts.report_card(r, "Images")
    assert images.dial.title == "2 image checks"
    assert [row.value for row in images.top.rows] == ["10", "1", "0"]
    r.budget = None
    r.reservations = None
    assert charts.report_card(r, "Images").bottom.rows == ()
    assert "unavailable" in chart_caption(r, "Overview")
    r.failures = 2
    assert "Meter health" in chart_caption(r, "Providers")


@pytest.mark.parametrize("single", [True, False])
def test_daily_price_has_its_own_line_below_time_axis(monkeypatch, single):
    report = sample()
    if single:
        report.timeline.pop(2)
    card = charts.daily_card(report, "Text estimate · $0.0257 USD · 40/40 calls")
    positions = {}
    draw_text = usage_card._text

    def record(canvas, x, y, value, *args, **kwargs):
        positions[value] = y  # The lower axis is drawn last.
        draw_text(canvas, x, y, value, *args, **kwargs)

    monkeypatch.setattr(usage_card, "_text", record)
    assert usage_card.render_usage(card)
    assert positions[card.note] - positions["00:00"] >= 28
    if not single:
        assert positions[card.note] - positions["00:30"] >= 28


def test_actual_png_for_all_pages_and_no_pillow_fallback(monkeypatch):
    r = sample()
    cards = [charts.report_card(r, name) for name in (*SECTIONS, *r.breakdowns)]
    cards.extend([charts.budget_card(r.budget), charts.member_card(7, 10)])
    for card in cards:
        raw = usage_card.render_usage(card)
        assert len(raw) < 1_000_000
        with Image.open(BytesIO(raw)) as im:
            assert im.format == "PNG"
            assert im.width > im.height >= 500
            im.verify()
    monkeypatch.setattr(usage_card, "new_canvas", lambda *_: None)
    assert usage_card.render_usage(cards[0]) is None


def test_no_data_and_disabled_quota_are_distinct():
    empty = Report(7, datetime(2026, 12, 1, tzinfo=timezone.utc), False)
    for name in SECTIONS:
        assert charts.report_card(empty, name).top.trend is None
    assert charts.report_card(empty, "Providers").dial.value == "—"
    assert charts.member_card(0, 0).top.rows[0].value == "Off"
    assert charts.member_card(11, 10).dial.value == "0"
    assert charts.member_card(1, 10).dial.value == "9"
    assert charts.member_card(1, 10).dial.legend[0].fraction == 0.1


async def test_rejected_attachment_retries_original_without_stale_images(monkeypatch):
    request = AsyncMock()
    request.edit_original_response.side_effect = [
        discord.Forbidden(AsyncMock(status=403, reason="no files"), "no files"),
        None,
    ]
    monkeypatch.setattr(delivery, "render_usage", lambda _: b"png")
    await delivery.deliver(
        request,
        chart=lambda: charts.member_card(1, 10),
        caption="private",
        text="fallback",
    )
    first, second = request.edit_original_response.await_args_list
    assert len(first.kwargs["attachments"]) == 1
    assert second.kwargs["attachments"] == []
    assert second.kwargs["content"] == "fallback"
    request.channel.send.assert_not_awaited()


async def test_render_error_keeps_private_text(monkeypatch):
    request = AsyncMock()

    def fail(_):
        raise RuntimeError("sensitive details")

    monkeypatch.setattr(delivery, "render_usage", fail)
    await delivery.deliver(
        request,
        chart=lambda: charts.member_card(1, 10),
        caption="private",
        text="fallback",
    )
    request.edit_original_response.assert_awaited_once_with(
        content="fallback", embed=None, attachments=[], view=None
    )

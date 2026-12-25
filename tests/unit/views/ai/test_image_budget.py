"""The budget page: only for the platform owner, and it shows both periods."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from core.runtime.ai import image_budget
from services.ai_gateway import ImageUsageReport
from views.ai import image_budget as page
from views.ai import panel

OWNER = 7


def event(user_id):
    return SimpleNamespace(
        user=SimpleNamespace(id=user_id),
        response=SimpleNamespace(is_done=Mock(return_value=False), defer=AsyncMock(), send_message=AsyncMock()),
        edit_original_response=AsyncMock(),
    )


@pytest.fixture
def report(monkeypatch):
    monkeypatch.setattr(page, "is_platform_owner", lambda user_id: user_id == OWNER)
    read = AsyncMock(return_value=ImageUsageReport(
        budget=image_budget.current(), today=1200, today_manual=1100, today_adventure=100,
        today_images=15, month=34567, month_images=400,
    ))
    monkeypatch.setattr(page.ai_gateway, "image_usage_report", read)
    return read


async def test_owner_sees_today_and_this_month_in_fallback(report, monkeypatch):
    monkeypatch.setattr("views.ai.usage_delivery.render_usage", lambda _: None)
    asked = event(OWNER)
    await page.open_image_budget(asked)
    asked.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    fields = {f.name: f.value for f in asked.edit_original_response.await_args.kwargs["embed"].fields}
    assert "**7,800** left\n1,200 of 9,000 · 15 requests" in fields["Today"]
    assert "**244,433** left\n34,567 of 279,000 · 400 requests" in fields["This month"]
    assert "**3,000** neurons for members and **1,500** for adventures" in fields["Daily limits"]
    assert "**10** requests across all servers" in fields["Daily limits"]
    assert "⚠️ Settings not used" not in fields


async def test_the_text_above_the_chart_names_what_one_server_may_use(report):
    """Seen live: adventures stood at 49%, and one server got no more pictures."""
    asked = event(OWNER)
    await page.open_image_budget(asked)
    said = asked.edit_original_response.await_args.kwargs["content"]
    assert "3,000 for members and 1,500 for adventures" in said


@pytest.mark.parametrize(("used", "limit", "reading"), [
    (0, 0, "Disabled · **0** left"),
    (0, 1000, " 0%`  **1,000** left"),
    (1, 1000, " <1%`  **999** left"),
    (999, 1000, " >99%`  **1** left"),
    (1001, 1000, " 100%`  **0** left"),
])
def test_budget_readings_at_boundaries(used, limit, reading):
    assert page.budget_meter(used, limit).endswith(reading)


async def test_nobody_else_sees_it(report):
    asked = event(8)
    await page.open_image_budget(asked)
    report.assert_not_awaited()
    assert asked.response.send_message.await_args.kwargs["ephemeral"] is True
    asked.edit_original_response.assert_not_awaited()


async def test_unreadable_ledger_is_said(report):
    report.side_effect = RuntimeError("secret")
    asked = event(OWNER)
    await page.open_image_budget(asked)
    assert "can't read" in asked.edit_original_response.await_args.kwargs["content"]


async def test_a_refused_setting_is_named(report, monkeypatch):
    monkeypatch.setenv("AI_IMAGE_DAILY_NEURONS", "lots")
    report.return_value = ImageUsageReport(image_budget.current(), 0, 0, 0, 0, 0, 0)
    asked = event(OWNER)
    await page.open_image_budget(asked)
    result = asked.edit_original_response.await_args.kwargs
    assert "AI_IMAGE_DAILY_NEURONS" in result["content"]
    assert result["attachments"][0].filename == "superbot-usage.png"


async def test_panel_button_and_the_way_back_after_a_restart(monkeypatch):
    opened = AsyncMock()
    monkeypatch.setattr(page, "open_image_budget", opened)
    monkeypatch.setattr("views.base.interaction_is_admin", lambda _: True)
    button = next(b for b in panel.AIPanelView().children if b.custom_id == "ai:image_budget")
    asked = event(OWNER)
    await button.callback(asked)
    await panel.handle_ai_interaction(asked, "image_budget", None, "1")
    assert opened.await_count == 2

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

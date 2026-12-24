"""Direct Discord callbacks own the terminal, not the unhandled router branch."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from core.runtime import usage
from views.diagnostic import monitor
from views.economy import main_panel, shop_panel
from views.treasury import menu


@pytest.fixture
def events(monkeypatch):
    rows = []
    monkeypatch.setattr(usage, "sink", rows.append)
    return rows


def press(key=111):
    return SimpleNamespace(
        id=key,
        guild_id=7,
        user=MagicMock(id=987654321),
        message=MagicMock(),
        response=AsyncMock(),
        edit_original_response=AsyncMock(),
        channel=None,
        data={"custom_id": "private-text"},
    )


@pytest.mark.asyncio
async def test_member_navigation_and_modal(events, monkeypatch):
    monkeypatch.setattr(main_panel, "safe_defer", AsyncMock(return_value=True))
    edit = AsyncMock(return_value=True)
    monkeypatch.setattr(main_panel, "safe_edit", edit)
    monkeypatch.setattr(
        "cogs.inventory_cog._build_combined_inventory", AsyncMock(return_value={})
    )
    monkeypatch.setattr(menu, "_panel_data", AsyncMock(return_value=(0, 0)))
    panel = main_panel.EconomyPanelView()
    first = press()
    await panel.shop_btn.callback(first)
    shop = first.response.edit_message.await_args.kwargs["view"]
    select = next(
        c for c in shop.children if isinstance(c, shop_panel._ShopPanelSelect)
    )
    select._values = [select.options[0].value]
    monkeypatch.setattr(shop_panel.db, "has_item", AsyncMock(return_value=False))
    monkeypatch.setattr(shop_panel.db, "get_coins", AsyncMock(return_value=0))
    await select.callback(press(112))
    await panel.inventory_btn.callback(press(113))
    assert any(
        c.custom_id == "economy:back" for c in edit.await_args.kwargs["view"].children
    )
    await panel.treasury_btn.callback(press(114))
    treasury = edit.await_args.kwargs["view"]
    opening = press(115)
    await treasury.contribute_btn.callback(opening)
    modal = opening.response.send_modal.await_args.args[0]
    modal.amount_input = SimpleNamespace(value="private-text")
    write = AsyncMock()
    monkeypatch.setattr(menu.treasury_service, "contribute", write)
    invalid = press(116)
    await modal.on_submit(invalid)
    write.assert_not_called()
    assert invalid.response.send_message.await_args.kwargs["ephemeral"]
    await treasury.refresh_btn.callback(press(117))
    assert [(e.feature, e.outcome) for e in events] == [
        ("economy.shop", "ok"),
        ("shop.select", "denied"),
        ("economy.inventory", "ok"),
        ("economy.treasury", "ok"),
        ("treasury.contribute", "ok"),
        ("treasury.modal", "denied"),
        ("treasury.refresh", "ok"),
    ]
    assert len({e.event_id for e in events}) == 7
    assert all(e.guild == 7 and e.kind == "interaction" for e in events)
    assert "private-text" not in repr(events)
    assert "987654321" not in repr(events)


@pytest.mark.asyncio
async def test_preview_denial_and_replay(events, monkeypatch):
    monkeypatch.setattr(monitor, "safe_defer", AsyncMock(return_value=True))
    read = AsyncMock()
    monkeypatch.setattr("services.usage_service.overview", read)
    btn = monitor.MonitorDetails(history=False)
    interaction = press()
    interaction.channel = MagicMock(spec=discord.TextChannel)
    interaction.channel.guild.owner_id = interaction.user.id
    monkeypatch.setattr(monitor.monitor, "private", lambda _: True)
    monkeypatch.setattr(monitor.config, "is_platform_owner", lambda _: False)
    for _ in range(2):
        await btn.callback(interaction)
    read.assert_not_awaited()
    assert [e.outcome for e in events] == ["denied", "denied"]
    assert events[0].event_id == events[1].event_id
    monkeypatch.setattr(monitor.config, "is_platform_owner", lambda _: True)
    read.return_value = SimpleNamespace(meter_available=False)
    interaction.id += 1
    await btn.callback(interaction)
    assert events[-1].outcome == "unavailable"
    assert (
        "unavailable" in interaction.edit_original_response.await_args.kwargs["content"]
    )


@pytest.mark.asyncio
async def test_failed_edit_and_timeout(events, monkeypatch):
    panel = main_panel.EconomyPanelView()
    monkeypatch.setattr(main_panel, "safe_defer", AsyncMock(return_value=False))
    await panel.inventory_btn.callback(press())
    interaction = press(112)
    interaction.response.edit_message.side_effect = TimeoutError
    with pytest.raises(TimeoutError):
        await panel.shop_btn.callback(interaction)
    assert [e.outcome for e in events] == ["error", "timeout"]

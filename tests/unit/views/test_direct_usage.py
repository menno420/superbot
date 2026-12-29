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
        response=AsyncMock(is_done=MagicMock(return_value=False)),
        edit_original_response=AsyncMock(is_done=MagicMock(return_value=False)),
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
    first.message.flags.ephemeral = True
    await panel.shop_btn.callback(first)
    shop = first.response.edit_message.await_args.kwargs["view"]
    select = next(
        c for c in shop.children if isinstance(c, shop_panel._ShopPanelSelect)
    )
    select._values = [select.options[0].value]
    monkeypatch.setattr(shop_panel.db, "has_item", AsyncMock(return_value=False))
    monkeypatch.setattr(shop_panel.db, "get_coins", AsyncMock(return_value=0))
    await select.callback(press(112))
    inv = press(113)
    inv.message.flags.ephemeral = True
    await panel.inventory_btn.callback(inv)
    assert any(
        c.custom_id == "economy:back" for c in edit.await_args.kwargs["view"].children
    )
    bank = press(114)
    bank.message.flags.ephemeral = True
    await panel.treasury_btn.callback(bank)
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
    interaction.message.flags.ephemeral = True
    interaction.response.edit_message.side_effect = TimeoutError
    with pytest.raises(TimeoutError):
        await panel.shop_btn.callback(interaction)
    assert [e.outcome for e in events] == ["error", "timeout"]


@pytest.mark.asyncio
async def test_inventory_and_back_callbacks_count_real_controls(events, monkeypatch):
    from cogs.inventory_cog import ITEM_CATALOGUE, UnifiedInventoryView

    monkeypatch.setattr(
        "core.runtime.interaction_helpers.safe_defer", AsyncMock(return_value=True)
    )
    edit = AsyncMock(return_value=True)
    monkeypatch.setattr("core.runtime.interaction_helpers.safe_edit", edit)
    monkeypatch.setattr(
        main_panel, "_build_economy_embed", AsyncMock(return_value=discord.Embed())
    )
    user = press().user
    hub = UnifiedInventoryView(
        user,
        user,
        {
            "Mining Materials": [
                ("stone", 1, ITEM_CATALOGUE["stone"]),
                ("diamond", 2, ITEM_CATALOGUE["diamond"]),
            ]
            * 10
        },
    )
    main_panel.attach_back_to_economy_button(hub, user)
    first = press()
    await next(
        c for c in hub.children if "Mining Materials" in (getattr(c, "label", "") or "")
    ).callback(first)
    category = first.response.edit_message.await_args.kwargs["view"]
    await category._cycle_sort(press(112))
    await category._next_page(press(113))
    await category._prev_page(press(114))
    filtered = press(115)
    filtered.data["values"] = ["Ore"]
    await category._on_filter(filtered)
    await category._back_to_hub(press(116))
    await next(c for c in hub.children if c.custom_id == "economy:back").callback(
        press(117)
    )
    panel = edit.await_args.kwargs["view"]
    await panel.overview_btn.callback(press(118))
    monkeypatch.setattr(
        shop_panel, "_build_economy_embed", AsyncMock(return_value=discord.Embed())
    )
    click = press(119)
    click.message.flags.ephemeral = True
    await panel.shop_btn.callback(click)
    shop = click.response.edit_message.await_args.kwargs["view"]
    back = next(c for c in shop.children if c.custom_id == "economy:shop:back")
    await back.callback(press(120))
    edit.return_value = False
    await back.callback(press(121))
    assert [e.feature for e in events] == [
        "inventory.category",
        "inventory.sort",
        "inventory.next",
        "inventory.previous",
        "inventory.filter",
        "inventory.back",
        "economy.back",
        "economy.overview",
        "economy.shop",
        "shop.back",
        "shop.back",
    ]
    assert all(e.outcome == "ok" for e in events[:-1])
    assert events[-1].outcome == "error"
    assert len({e.event_id for e in events}) == 11
    assert "Ore" not in repr(events)


@pytest.mark.asyncio
async def test_report_controls_only_record_fixed_labels_after_read(events, monkeypatch):
    from views.ai import usage as page

    monkeypatch.setattr(page.config, "is_platform_owner", lambda _: True)
    monkeypatch.setattr(page, "safe_defer", AsyncMock(return_value=True))
    show = AsyncMock()
    monkeypatch.setattr(page, "_show", show)
    view = page.UsageView()
    view.section._values = ["private-text"]
    for i, control in enumerate(
        [
            view.here,
            view.mode,
            view.section,
            view.week,
            view.today,
            view.month,
            view.reload_data,
        ]
    ):
        await control.callback(press(200 + i))
    assert [e.feature for e in events] == [
        "usage.scope",
        "usage.mode",
        "usage.section",
        "usage.period",
        "usage.period",
        "usage.period",
        "usage.refresh",
    ]
    assert "private-text" not in repr(events)
    monkeypatch.setattr(page.config, "is_platform_owner", lambda _: False)
    denied = press(207)
    denied.response.is_done = MagicMock(return_value=False)
    assert not await view.interaction_check(denied)
    await view.reload_data.callback(denied)
    assert events[-1].outcome == "denied"
    assert show.await_count == 7

"""Presence guard. Private delivery and Back are tested with Inventory."""

from views.economy.main_panel import EconomyPanelView


async def test_economy_panel_has_treasury_button():
    assert "economy:treasury" in [c.custom_id for c in EconomyPanelView().children]

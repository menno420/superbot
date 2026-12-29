"""Personal Economy buttons keep the caller's wallet and inventory private."""

from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from cogs import inventory_cog
from views.economy.main_panel import EconomyPanelView, attach_back_to_economy_button
from views.treasury import menu


def _author():
    return MagicMock(spec=discord.Member, id=7, display_name="tester")


@pytest.mark.asyncio
@pytest.mark.parametrize("target", ["treasury", "inventory"])
@pytest.mark.parametrize("state", ["fresh", "done", "expired"])
async def test_personal_economy_navigation(target, state, monkeypatch):
    inventory = AsyncMock(return_value={})
    treasury = AsyncMock(return_value=(123, 789))
    monkeypatch.setattr(inventory_cog, "_build_combined_inventory", inventory)
    monkeypatch.setattr(menu, "_panel_data", treasury)
    interaction = MagicMock(user=_author(), guild_id=99, id=123)
    interaction.message = MagicMock(id=42, webhook_id=None)
    interaction.message.flags.ephemeral = True
    interaction.type = discord.InteractionType.component
    interaction.response.type = discord.InteractionResponseType.deferred_message_update
    interaction.response.is_done.return_value = state == "done"
    interaction.response.defer = AsyncMock()
    if state == "expired":
        interaction.response.defer.side_effect = discord.NotFound(
            MagicMock(), "expired"
        )
    interaction.edit_original_response = AsyncMock(
        return_value=MagicMock(spec=discord.InteractionMessage)
    )

    def defer(**kwargs):
        interaction.response.is_done.return_value = True

    if state == "fresh":
        interaction.response.defer.side_effect = defer
    button = getattr(EconomyPanelView.for_old_message(), target + "_btn")
    await button.callback(interaction)
    interaction.message.edit.assert_not_called()
    if state != "fresh":
        inventory.assert_not_called()
        treasury.assert_not_called()
        interaction.edit_original_response.assert_not_called()
        return
    interaction.response.defer.assert_awaited_once_with(ephemeral=False, thinking=False)
    view = interaction.edit_original_response.await_args.kwargs["view"]
    assert view.message is interaction.edit_original_response.return_value
    # Exactly one way back to Economy: the treasury brings its own.
    backs = {"economy:back", "nav:hub:economy"} & {c.custom_id for c in view.children}
    assert backs == {"nav:hub:economy" if target == "treasury" else "economy:back"}


@pytest.mark.asyncio
@pytest.mark.parametrize("target", ["treasury", "inventory"])
@pytest.mark.parametrize("failed", [False, True])
async def test_shared_economy_never_edits_in_personal_details(target, failed, monkeypatch):
    inventory = AsyncMock(return_value={})
    treasury = AsyncMock(return_value=(123, 789))
    monkeypatch.setattr(inventory_cog, "_build_combined_inventory", inventory)
    monkeypatch.setattr(menu, "_panel_data", treasury)
    press = MagicMock(user=_author(), guild_id=99, id=123)
    press.message.flags.ephemeral = False
    press.response.is_done.side_effect = [False, False, True]
    press.response.defer = AsyncMock()
    press.followup.send = AsyncMock()
    if failed:
        press.followup.send.side_effect = discord.NotFound(MagicMock(status=404), "expired")
    button = getattr(EconomyPanelView.for_old_message(), target + "_btn")
    await button.callback(press)
    press.followup.send.assert_awaited_once()
    sent = press.followup.send.await_args.kwargs
    assert sent["ephemeral"] is True
    if not failed:
        assert sent["view"].message is press.followup.send.return_value
    if target == "treasury":
        treasury.assert_awaited_once_with(7, 99)
        assert any("789" in field.value for field in sent["embed"].fields)
    else:
        inventory.assert_awaited_once_with(7, 99)
    press.edit_original_response.assert_not_called()
    press.message.edit.assert_not_called()
    press.response.edit_message.assert_not_called()
    press.channel.send.assert_not_called()


@pytest.mark.asyncio
async def test_inventory_is_self_only_and_public_on_prefix(monkeypatch):
    read = AsyncMock(return_value={})
    monkeypatch.setattr(inventory_cog, "_build_combined_inventory", read)
    cog = inventory_cog.InventoryCog(MagicMock())
    ctx = MagicMock(author=_author(), guild=MagicMock(id=99), send=AsyncMock())
    await cog.inventory.callback(cog, ctx, MagicMock(id=8))
    assert "private" in ctx.send.await_args.args[0]
    read.assert_not_called()
    await cog.inventory.callback(cog, ctx, None)
    assert isinstance(
        ctx.send.await_args.kwargs["view"], inventory_cog.UnifiedInventoryView
    )
    read.assert_awaited_once_with(7, 99)


def test_attach_back_to_economy_button_adds_economy_back_id():
    """The helper must add a button with the canonical
    ``custom_id="economy:back"`` so other call sites can rely on it.
    """
    view = discord.ui.View()
    added = attach_back_to_economy_button(view, _author())
    assert added is True
    ids = [getattr(c, "custom_id", None) for c in view.children]
    assert "economy:back" in ids


def test_attach_back_to_economy_button_no_op_at_component_cap():
    """When the view already has 25 children Discord rejects more — the
    helper must no-op without raising (matches the contract of the
    sibling Games / Settings / Admin helpers).
    """
    view = discord.ui.View()
    for i in range(25):
        view.add_item(
            discord.ui.Button(
                label=f"b{i}",
                custom_id=f"x:{i}",
                row=i // 5,
            ),
        )
    added = attach_back_to_economy_button(view, _author())
    assert added is False
    assert len(view.children) == 25


def test_new_economy_panels_leave_inventory_to_character():
    assert "economy:inventory" not in [c.custom_id for c in EconomyPanelView().children]

"""The vault moves things you pick from a list; nobody types a name."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from utils.mining.market import TradeResult
from views.mining import vault_panel
from views.mining.vault_panel import MiningVaultView

_AUTHOR = SimpleNamespace(id=1, display_name="Digger")


async def _view(pack, vault) -> MiningVaultView:
    with patch.multiple(
        "views.mining.vault_panel.db",
        get_mining_inventory=AsyncMock(return_value=pack),
        get_vault=AsyncMock(return_value=vault),
    ):
        return await MiningVaultView.create(_AUTHOR, 99)


def _selects(view):
    return [c for c in view.children if isinstance(c, discord.ui.Select)]


@pytest.mark.asyncio
async def test_a_list_is_there_only_when_it_has_something():
    assert _selects(await _view({}, {})) == []
    assert _selects(await _view({"iron": 0}, {})) == []
    assert len(_selects(await _view({"iron": 3}, {"gold": 1}))) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("into_vault", [True, False])
async def test_picking_moves_the_whole_stack(into_vault):
    store = {"iron": 7}
    view = await _view(*((store, {}) if into_vault else ({}, store)))
    select = _selects(view)[0]
    select._values = ["iron"]
    ok = AsyncMock(return_value=TradeResult(True, "moved"))
    name = "vault_deposit" if into_vault else "vault_withdraw"
    with (
        patch("views.mining.more_select.safe_defer", AsyncMock(return_value=True)),
        patch.object(vault_panel.mining_workflow, name, ok),
        patch.object(MiningVaultView, "show", AsyncMock()) as show,
    ):
        await select.callback(MagicMock())
    ok.assert_awaited_once_with(1, 99, "iron", 7)
    show.assert_awaited_once()

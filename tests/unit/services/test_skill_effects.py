"""What skills do in the small games."""

from __future__ import annotations

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import pytest

from services import character_service, farm_workflow, mining_workflow
from utils import skill_trees
from utils.creatures import CREATURES, catch_chance

from utils.mining import workshop

# ruff: noqa: S101


@pytest.fixture
def perks(monkeypatch):
    has: dict[str, int] = {}
    monkeypatch.setattr(character_service, "perks_of", AsyncMock(return_value=has))
    # Chances of 100 or 0 percent, so nothing here depends on luck.
    return has


@pytest.fixture
def no_store(monkeypatch):
    @asynccontextmanager
    async def transaction():
        yield None

    for module in (mining_workflow, farm_workflow):
        monkeypatch.setattr(module.db, "transaction", transaction)
        monkeypatch.setattr(module.game_xp_service, "award", AsyncMock(return_value=None))


async def test_more_wood(perks, no_store, monkeypatch):
    db = mining_workflow.db
    monkeypatch.setattr(db, "get_mining_inventory", AsyncMock(return_value={}))
    monkeypatch.setattr(db, "update_mining_item", AsyncMock())
    monkeypatch.setattr(mining_workflow.rewards, "roll_harvest_amount", lambda **_: 3)
    assert (await mining_workflow.harvest(1, 2)).amount == 3
    perks[skill_trees.WOOD] = 100
    assert (await mining_workflow.harvest(1, 2)).amount == 6


async def test_gear_that_is_spared_does_not_wear(perks, no_store, monkeypatch):
    db = mining_workflow.db
    monkeypatch.setattr(db, "get_gear_wear", AsyncMock(return_value={}))
    worn = AsyncMock()
    monkeypatch.setattr(db, "set_gear_wear", worn)

    async def tick():
        await mining_workflow.wear_tick(
            1, 2, action=workshop.ACTION_MINE, depth=0, equipped={"tool": "pickaxe"}
        )

    perks[skill_trees.WEAR] = 100
    await tick()
    worn.assert_not_awaited()
    perks.clear()
    await tick()
    worn.assert_awaited_once()


async def test_eggs_are_worth_more(perks, no_store, monkeypatch):
    monkeypatch.setattr(farm_workflow.farm_mod, "golden_eggs", lambda _eggs: 0)
    db = farm_workflow.db
    monkeypatch.setattr(db, "get_chicken_farm", AsyncMock(return_value=(2, 10, 1, 1)))
    monkeypatch.setattr(db, "set_chicken_farm", AsyncMock())
    monkeypatch.setattr(farm_workflow.score_service, "add", AsyncMock())
    monkeypatch.setattr(farm_workflow.bus, "emit", AsyncMock())
    credit = AsyncMock(return_value=1)
    monkeypatch.setattr(farm_workflow.economy_service, "credit_in_txn", credit)
    plain = (await farm_workflow.collect(1, 2)).coins_earned
    perks[skill_trees.EGGS] = 100
    assert (await farm_workflow.collect(1, 2)).coins_earned == 2 * plain


def test_catching_gets_easier_but_never_certain():
    creature = CREATURES[0]
    assert catch_chance(creature, 1, 0.1) > catch_chance(creature, 1)
    assert catch_chance(creature, 99, 5.0) < 1

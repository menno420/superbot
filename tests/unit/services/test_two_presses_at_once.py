"""Two presses at the same moment, on a real database.

A payout that reads first and writes later pays twice when somebody presses twice
fast. Mocks can't show that, so these tests need Postgres.
"""

import asyncio
import os
import time

import pytest
import pytest_asyncio

from services import (
    earning_service,
    economy_service,
    farm_workflow,
    fishing_workflow,
    game_wager_workflow,
    mining_workflow,
)
from utils import db
from utils.db import pool

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL unset — real-Postgres test",
)

GUILD, ANN, BOB = 990_001, 990_011, 990_012


@pytest_asyncio.fixture(autouse=True)
async def rows():
    await db.init()
    for user in (ANN, BOB):
        await db.set_coins(user, GUILD, 0)
        await db.set_chicken_farm(user, GUILD, 1, 0, int(time.time()), 0)
        await db.set_mining_inventory(str(user), GUILD, {})
        await db.set_vault_level(str(user), GUILD, 0)
        await db.set_rod_tier(user, GUILD, 0)
    yield
    await db.close()


async def twice(action):
    return await asyncio.gather(*(action() for _ in range(2)))


async def coins(user=ANN):
    return await db.get_coins(user, GUILD)


async def test_eggs_are_paid_once():
    await db.set_chicken_farm(ANN, GUILD, 3, 15, int(time.time()), 0)
    results = await twice(lambda: farm_workflow.collect(ANN, GUILD))
    assert [r.success for r in results].count(True) == 1
    assert await coins() == sum(r.coins_earned for r in results)


async def test_two_hens_bought_are_two_hens():
    await db.set_coins(ANN, GUILD, 100_000)
    results = await twice(lambda: farm_workflow.buy_chicken(ANN, GUILD))
    bought = [r.success for r in results].count(True)
    assert (await db.get_chicken_farm(ANN, GUILD))[0] == 1 + bought


async def test_ore_is_sold_once():
    await db.set_mining_inventory(str(ANN), GUILD, {"stone": 10})
    results = await twice(lambda: mining_workflow.sell_all(ANN, GUILD))
    assert [r.ok for r in results].count(True) == 1

    before = await coins()
    await db.set_mining_inventory(str(ANN), GUILD, {"stone": 10})
    results = await twice(lambda: mining_workflow.sell(ANN, GUILD, "stone", 10))
    assert [r.ok for r in results].count(True) == 1
    assert await coins() == 2 * before


async def test_two_upgrades_paid_are_two_upgrades():
    await db.set_coins(ANN, GUILD, 1_000_000)
    results = await twice(lambda: mining_workflow.vault_upgrade(ANN, GUILD))
    assert await db.get_vault_level(str(ANN), GUILD) == [r.ok for r in results].count(True)
    start = await db.get_rod_tier(ANN, GUILD)
    results = await twice(lambda: fishing_workflow.buy_rod(ANN, GUILD))
    assert await db.get_rod_tier(ANN, GUILD) == start + [r.success for r in results].count(True)


async def test_a_gift_never_makes_coins():
    await db.set_coins(ANN, GUILD, 100)

    async def give():
        try:
            await economy_service.transfer(GUILD, ANN, BOB, 100, reason="gift")
        except economy_service.InsufficientFundsError:
            pass

    await asyncio.gather(*(give() for _ in range(5)))
    assert (await coins(ANN), await coins(BOB)) == (0, 100)


async def test_a_debit_never_spends_what_is_gone():
    await db.set_coins(ANN, GUILD, 100)

    async def pay():
        try:
            await economy_service.debit(GUILD, ANN, 100, reason="test")
        except economy_service.InsufficientFundsError:
            return 0
        return 1

    assert sum(await asyncio.gather(*(pay() for _ in range(5)))) == 1


async def test_the_daily_and_a_job_pay_once():
    await pool.execute("DELETE FROM economy WHERE guild_id=$1", (GUILD,))
    claims = await twice(lambda: earning_service.claim_daily(ANN, GUILD))
    assert sorted(bool(c.wait) for c in claims) == [False, True]
    turns = await twice(lambda: earning_service.work(ANN, GUILD, "janitor"))
    assert sorted(bool(t.wait) for t in turns) == [False, True]
    assert await coins() == sum(c.amount for c in claims) + sum(t.pay for t in turns)


async def test_a_blackjack_stake_leaves_at_the_deal_and_comes_back_once():
    await db.set_coins(ANN, GUILD, 100)
    hand = {"guild_id": GUILD, "user_id": ANN, "channel_id": 5, "subsystem": "test_stake"}
    await game_wager_workflow.enter_tournament(**hand, version=1, fee=40, reason="t")
    await game_wager_workflow.raise_stake(**hand, version=1, extra=40, reason="t")
    assert await coins() == 20
    with pytest.raises(economy_service.InsufficientFundsError):
        await game_wager_workflow.raise_stake(**hand, version=1, extra=40, reason="t")
    assert await coins() == 20

    async def win():
        return await game_wager_workflow.settle_solo(**hand, gain=80, reason="t")

    assert sorted(r.amount for r in await twice(win)) == [0, 160]
    assert await coins() == 180

    await game_wager_workflow.enter_tournament(**hand, version=1, fee=100, reason="t")
    await game_wager_workflow.settle_solo(**hand, gain=-100, reason="t")
    assert await coins() == 80

    # A restart in the middle of a hand gives the stake back.
    await game_wager_workflow.enter_tournament(**hand, version=1, fee=80, reason="t")
    await game_wager_workflow.recover_escrow("test_stake", reason="t", guild_id=GUILD)
    assert await coins() == 80

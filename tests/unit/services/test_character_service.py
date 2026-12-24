"""Choosing a character and training it: rules in memory, storage on Postgres."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio

from services import character_service as service
from services import economy_service, game_xp_service
from utils import db
from utils.db import pool
from utils.mining import rewards
from utils.mining.exploration import explore_from_state
from utils.equipment import EffectiveStats

GUILD, USER = 991_231, 771_231


@pytest.fixture
def stored(monkeypatch):
    """A member's row in memory; tests change the dictionary."""
    row = {"character": None, "changes": 0, "points": {}, "paid": []}

    @asynccontextmanager
    async def transaction():
        yield None

    async def set_character(_user, _guild, key, *, changes, conn):
        if row.get("race") or changes != row["changes"]:
            return False
        row.update(character=key, changes=changes + 1)
        return True

    async def debit(_conn, _guild, _user, amount, **_):
        if amount > row.get("coins", 0):
            raise economy_service.InsufficientFundsError
        row["paid"].append(amount)
        return row["coins"] - amount

    async def add(_user, _guild, gained, *, conn=None):
        for stat, points in gained.items():
            row["points"][stat] = row["points"].get(stat, 0) + points

    monkeypatch.setattr(service.db, "transaction", transaction)
    monkeypatch.setattr(service.db, "set_character", set_character)
    monkeypatch.setattr(service.db, "add_stat_points", add)
    monkeypatch.setattr(
        service.db,
        "get_character",
        AsyncMock(side_effect=lambda *_, **__: (row["character"], row["changes"])),
    )
    monkeypatch.setattr(
        service.db, "get_stat_points", AsyncMock(side_effect=lambda *_, **__: row["points"])
    )
    async def forget(_user, _guild, keys, *, conn):
        for key in keys:
            del row["skills"][key]

    row["skills"] = {}
    monkeypatch.setattr(
        service.db, "get_skills", AsyncMock(side_effect=lambda *_, **__: dict(row["skills"]))
    )
    monkeypatch.setattr(service.db, "lock_skills", AsyncMock())
    monkeypatch.setattr(service.db, "forget_skills", forget)
    monkeypatch.setattr(
        service.db, "get_total_xp", AsyncMock(side_effect=lambda *_, **__: row.get("xp", 0))
    )
    monkeypatch.setattr(service.economy_service, "debit_in_txn", debit)
    monkeypatch.setattr(service.bus, "emit", AsyncMock())
    return row


async def test_the_first_choice_is_free_and_the_next_costs(stored):
    assert (await service.choose(GUILD, USER, "mage", seen=0)).ok
    assert stored["paid"] == []
    poor = await service.choose(GUILD, USER, "scout", seen=1)
    assert not poor.ok and "500" in poor.message and stored["character"] == "mage"
    stored["coins"] = 600
    assert (await service.choose(GUILD, USER, "scout", seen=1)).ok
    assert stored["paid"] == [service.CHANGE_COST]


async def test_an_old_screen_that_says_free_never_charges(stored):
    stored["coins"] = 9999
    await service.choose(GUILD, USER, "mage", seen=0)
    late = await service.choose(GUILD, USER, "scout", seen=0)
    assert not late.ok and stored["paid"] == [] and stored["character"] == "mage"


async def test_no_choice_that_changes_nothing(stored):
    assert not (await service.choose(GUILD, USER, "wanderer", seen=0)).ok
    assert not (await service.choose(GUILD, USER, "dragon", seen=0)).ok
    stored["race"] = True
    assert not (await service.choose(GUILD, USER, "mage", seen=0)).ok
    assert stored["changes"] == 0


async def test_what_you_learned_stays_and_the_lead_does_not(stored):
    await service.choose(GUILD, USER, "warrior", seen=0)
    await service.train(GUILD, USER, "mine", 100)
    learned = dict(stored["points"])
    assert learned == {"strength": 15_000}
    as_mage = await service.sheet(GUILD, USER, "mage")
    assert as_mage.levels["magic"] == 3 and as_mage.levels["strength"] == 1
    assert stored["points"] == learned and stored["character"] == "warrior"


async def test_a_head_start_does_not_pay_for_skills_after_you_leave_it(stored):
    stored["coins"] = 9999
    await service.choose(GUILD, USER, "warrior", seen=0)
    stored["skills"] = {"strong_arms": 3}  # three points of the head start
    back = await service.choose(GUILD, USER, "mage", seen=1)
    assert back.ok and "came back" in back.message and stored["skills"] == {}

    # What somebody can still pay stays theirs.
    stored["skills"] = {"spark": 1}
    stored["xp"] = 300  # two game levels
    stored["points"] = {"magic": 20_000}
    kept = await service.choose(GUILD, USER, "scout", seen=2)
    assert kept.ok and "came back" not in kept.message
    assert stored["skills"] == {"spark": 1}


async def test_skills_make_you_learn_faster(stored):
    stored["skills"] = {"bookworm": 3}
    await service.train(GUILD, USER, "quiz", 10)
    assert stored["points"]["wits"] == 1150
    await service.train(GUILD, USER, "craft", 10)  # that is another skill
    assert stored["points"]["wits"] == 2150


async def test_the_caller_can_say_what_it_trains(stored):
    await service.train(GUILD, USER, "adventure_roll", 5, trains={"heart": 1})
    assert stored["points"]["heart"] == 500
    assert await service.train(GUILD, USER, "unknown", 5) == {}


def test_skill_points_change_what_you_find():
    # They promised more ore and more loot and did nothing until 2026-12-24.
    best_tool = {"tool": "diamond pickaxe"}
    extra = EffectiveStats(mining_power=10, loot_bonus=10)
    without = rewards.mine_multiplier(best_tool, {})
    assert rewards.mine_multiplier(best_tool, {}, EffectiveStats()) == without
    assert 1.5 * without < rewards.mine_multiplier(best_tool, {}, extra) < 2 * without

    import random

    def found(extra):
        rng = random.Random(7)
        total = 0
        for _ in range(4000):
            _, item, amount = explore_from_state(
                {"tool": "pickaxe", "light": "torch"}, {}, extra=extra, rng=rng
            )
            total += max(0, amount)
        return total

    assert 1.2 < found(extra) / found(None) < 2.2


# ------------------------------------------------------------- the real database


@pytest_asyncio.fixture
async def postgres():
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL unset — real-Postgres test skipped (CI)")
    await pool.init()

    async def clean():
        for table in ("player_characters", "player_stats", "game_xp"):
            await pool.execute(
                f"DELETE FROM {table} WHERE guild_id=$1",  # noqa: S608
                (GUILD,),
            )

    await clean()
    try:
        yield
    finally:
        await clean()
        await pool.close()


async def test_storage(postgres):
    async with db.transaction() as conn:
        assert await db.set_character(USER, GUILD, "mage", changes=0, conn=conn)
        assert not await db.set_character(USER, GUILD, "scout", changes=0, conn=conn)
        assert await db.set_character(USER, GUILD, "scout", changes=1, conn=conn)
    assert await db.get_character(USER, GUILD) == ("scout", 2)
    for _ in range(2):
        await db.add_stat_points(USER, GUILD, {"luck": 25, "agility": 75})
    assert await db.get_stat_points(USER, GUILD) == {"luck": 50, "agility": 150}


async def test_playing_trains(postgres):
    async with db.transaction() as conn:
        await db.set_character(USER, GUILD, "scout", changes=0, conn=conn)
        award = await game_xp_service.award(
            GUILD, USER, game=game_xp_service.GAME_FISHING, action="fish", conn=conn
        )
    assert award is not None and award.amount == 5
    # 3.75 XP at one and a half times, and 1.25 at one and a quarter.
    assert await db.get_stat_points(USER, GUILD) == {"agility": 562, "luck": 156}


async def test_earlier_xp_becomes_stats_once(postgres):
    script = (
        Path(service.__file__).parents[1] / "migrations" / "123_characters.sql"
    ).read_text(encoding="utf-8")
    await pool.execute(
        "INSERT INTO game_xp (user_id, guild_id, game, xp) "
        "VALUES ($1, $2, 'mining', 500), ($1, $2, 'quiz', 40)",
        (USER, GUILD),
    )
    for _ in range(2):  # a second run changes nothing
        await pool.execute(script)
        assert await db.get_stat_points(USER, GUILD) == {
            "strength": 40_000,
            "magic": 5_000,
            "luck": 5_000,
            "wits": 4_000,
        }

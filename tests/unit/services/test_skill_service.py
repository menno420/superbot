"""Learning, taking along and giving back: in memory and on Postgres."""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio

from services import character_service, economy_service
from services import skill_service as service
from utils import db
from utils.characters import POINTS, xp_to_reach
from utils.db import pool

# ruff: noqa: S101, S608

GUILD, USER = 991_240, 771_240


def _memory(monkeypatch):
    """The storage as a dictionary; ``coins`` and levels are set by the test."""
    row = SimpleNamespace(ranks={}, taken=[], stats={}, xp=0, coins=0)

    @asynccontextmanager
    async def transaction():
        before = dict(row.ranks), list(row.taken), row.coins
        try:
            yield None
        except Exception:
            row.ranks, row.taken, row.coins = before
            raise

    async def set_rank(_user, _guild, skill, rank, *, taken, conn):
        if skill not in row.ranks and taken:
            row.taken.append(skill)
        row.ranks[skill] = rank

    async def set_taken(_user, _guild, skills, *, conn):
        row.taken = [s for s in row.ranks if s in skills]

    async def forget(_user, _guild, skills, *, conn):
        for skill in skills:
            del row.ranks[skill]
        row.taken = [s for s in row.taken if s in row.ranks]

    async def debit(_conn, _guild, _user, amount, **_):
        if amount > row.coins:
            raise economy_service.InsufficientFundsError
        row.coins -= amount
        return row.coins

    reads = {
        "get_character": lambda: (None, 0),
        "get_stat_points": lambda: row.stats,
        "get_total_xp": lambda: row.xp,
        "get_skills": lambda: dict(row.ranks),
        "get_taken_moves": lambda: tuple(row.taken),
    }
    for name, read in reads.items():
        fake = AsyncMock(side_effect=lambda *_, _read=read, **__: _read())
        monkeypatch.setattr(db, name, fake)
    monkeypatch.setattr(db, "transaction", transaction)
    monkeypatch.setattr(db, "lock_skills", AsyncMock())
    monkeypatch.setattr(db, "set_skill_rank", set_rank)
    monkeypatch.setattr(db, "set_taken_moves", set_taken)
    monkeypatch.setattr(db, "forget_skills", forget)
    monkeypatch.setattr(economy_service, "debit_in_txn", debit)

    async def give(*, level=0, coins=0, **levels):
        row.xp, row.coins = xp_to_reach(level), coins
        row.stats = {stat: xp_to_reach(n) * POINTS for stat, n in levels.items()}

    return give


async def _clean():
    for table in ("learned_skills", "player_stats", "game_xp", "player_characters"):
        await pool.execute(f"DELETE FROM {table} WHERE guild_id = $1", (GUILD,))


async def _give(*, level=0, coins=0, **levels):
    await _clean()
    await pool.execute(
        "INSERT INTO game_xp (user_id, guild_id, game, xp) VALUES ($1, $2, 'mining', $3)",
        (USER, GUILD, xp_to_reach(level)),
    )
    await db.add_stat_points(
        USER, GUILD, {stat: xp_to_reach(n) * POINTS for stat, n in levels.items()}
    )
    has = await db.get_coins(USER, GUILD)
    async with db.transaction() as conn:
        if coins > has:
            await economy_service.credit_in_txn(
                conn, GUILD, USER, coins - has, reason="test", actor_id=USER
            )
        elif coins < has:
            await economy_service.debit_in_txn(
                conn, GUILD, USER, has - coins, reason="test", actor_id=USER
            )


@pytest_asyncio.fixture(params=["memory", "postgres"])
async def give(request, monkeypatch):
    monkeypatch.setattr(service.bus, "emit", AsyncMock())
    if request.param == "memory":
        yield _memory(monkeypatch)
        return
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL unset — real-Postgres test skipped (CI)")
    await pool.init()
    try:
        yield _give
    finally:
        await _clean()
        await pool.close()


async def test_a_point_is_spent_once_and_says_what_it_did(give):
    await give(strength=2)
    assert await service.available_points(GUILD, USER) == 2
    first = await service.learn(GUILD, USER, "strong_arms")
    assert first.ok and "1 of 3" in first.message
    assert (await service.learn(GUILD, USER, "strong_arms")).ok
    empty = await service.learn(GUILD, USER, "strong_arms")
    assert not empty.ok and "no points" in empty.message
    assert not (await service.learn(GUILD, USER, "big_heart")).ok  # level 0
    assert not (await service.learn(GUILD, USER, "dragon")).ok
    now = await service.known(GUILD, USER)
    assert now.ranks == {"strong_arms": 2} and now.points.total == 0
    assert (await character_service.perks_of(GUILD, USER))["hit"] == 2


async def test_two_presses_at_once_cannot_spend_one_point_twice(give, request):
    if "memory" in request.node.name:
        pytest.skip("needs the lock of the real database")
    await give(heart=1)
    done = await asyncio.gather(
        *(service.learn(GUILD, USER, k) for k in ("big_heart", "gentle_hands", "big_heart"))
    )
    assert [r.ok for r in done].count(True) == 1


async def test_new_moves_come_along_until_there_are_three(give):
    stats = ("strength", "agility", "wits", "magic")
    await give(**dict.fromkeys(stats, 1))
    for key in ("heavy_blow", "sidestep", "weak_spot", "drain"):
        last = await service.learn(GUILD, USER, key)
        assert last.ok
    assert "My moves" in last.message
    moves = await character_service.moves_of(GUILD, USER)
    assert moves == ("heavy_blow", "sidestep", "weak_spot")

    assert (await service.take_along(GUILD, USER, ["drain"])).ok
    assert await character_service.moves_of(GUILD, USER) == ("drain",)
    for wrong in (["coin_toss"], ["gone"], ["heavy_blow", "sidestep", "weak_spot", "drain"]):
        assert not (await service.take_along(GUILD, USER, wrong)).ok
    assert await character_service.moves_of(GUILD, USER) == ("drain",)
    none = await service.take_along(GUILD, USER, [])
    assert none.ok and await character_service.moves_of(GUILD, USER) == ()


async def test_a_skill_that_is_no_move_cannot_come_along(give):
    await give(strength=1)
    await service.learn(GUILD, USER, "strong_arms")
    assert not (await service.take_along(GUILD, USER, ["strong_arms"])).ok


async def test_giving_back_one_tree_or_all(give):
    await give(level=3, strength=1, heart=1, coins=1000)
    for key in ("strong_arms", "big_heart", "heavy_blow"):
        assert (await service.learn(GUILD, USER, key)).ok
    one, all_ = service.respec_cost(3, one_tree=True), service.respec_cost(3)
    assert one < all_
    old = await service.respec(GUILD, USER, "strength", seen=one - 25)
    assert not old.ok and "price" in old.message
    back = await service.respec(GUILD, USER, "strength", seen=one)
    assert back.ok and str(one) in back.message
    assert str(1000 - one) not in back.message
    assert (await service.known(GUILD, USER)).ranks == {"big_heart": 1}
    again = await service.respec(GUILD, USER, "strength", seen=one)
    assert not again.ok and "nothing" in again.message
    assert (await service.respec(GUILD, USER, seen=all_)).ok
    assert (await service.known(GUILD, USER)).ranks == {}
    assert not (await service.respec(GUILD, USER, "dragon", seen=one)).ok


async def test_who_cannot_pay_keeps_everything(give):
    await give(strength=1, coins=10)
    await service.learn(GUILD, USER, "heavy_blow")
    poor = await service.respec(GUILD, USER, seen=service.respec_cost(0))
    assert not poor.ok
    assert await character_service.moves_of(GUILD, USER) == ("heavy_blow",)


async def test_another_character_that_cannot_pay_gives_the_points_back(give, request):
    if "memory" in request.node.name:
        pytest.skip("test_character_service has it in memory")
    await give()
    assert (await character_service.choose(GUILD, USER, "warrior", seen=0)).ok
    assert await service.available_points(GUILD, USER) == 5  # the head start
    for _ in range(3):
        assert (await service.learn(GUILD, USER, "strong_arms")).ok
    await pool.execute(
        "UPDATE player_characters SET changes = 0 WHERE guild_id = $1", (GUILD,)
    )
    result = await character_service.choose(GUILD, USER, "mage", seen=0)
    assert result.ok and "came back" in result.message
    assert await service.available_points(GUILD, USER) == 5

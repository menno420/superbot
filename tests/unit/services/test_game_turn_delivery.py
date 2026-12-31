"""Reacquiring a member turn in a subscriber's child must not block delivery."""

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core import events
from services import creature_workflow as creatures
from services import farm_workflow as farm
from services import fishing_workflow as fishing
from services import game_xp_service as xp
from services import mining_workflow as mining
from utils import member_turns


@pytest.mark.parametrize("workflow", ["harvest", "collect", "fish", "catch"])
async def test_game_notifications_can_await_child_turn(monkeypatch, workflow):
    trace = []
    committed = False

    @asynccontextmanager
    async def transaction():
        nonlocal committed
        yield object()
        committed = True

    @member_turns.one_at_a_time
    async def read(user_id, guild_id):
        assert committed and (user_id, guild_id) == (42, 7)

    def subscribe(name):
        async def handler(**payload):
            await asyncio.create_task(read(payload["user_id"], payload["guild_id"]))
            trace.append(name)

        bus.on(name, handler)

    bus = events.EventBus()
    monkeypatch.setattr(events, "_HANDLER_TIMEOUT", 0.3)
    monkeypatch.setattr(xp, "bus", bus)
    monkeypatch.setattr(farm, "bus", bus)
    monkeypatch.setattr(xp.usage, "committed", lambda *_: None)
    monkeypatch.setattr(farm.db, "transaction", transaction)
    monkeypatch.setattr(farm.character_service, "perks_of", AsyncMock(return_value={}))
    monkeypatch.setattr(farm.score_service, "add", AsyncMock())
    monkeypatch.setattr(farm.db, "update_mining_item", AsyncMock())
    award = xp.GameXpAward(7, 42, "farm", workflow, 3, 100, 100, 1, True)
    monkeypatch.setattr(xp, "award", AsyncMock(return_value=award))
    expected = [xp.EVT_GAME_XP_AWARDED, xp.EVT_GAME_LEVEL_UP]
    if workflow == "collect":
        expected.insert(0, farm.economy_service.EVT_BALANCE_CHANGED)
    for name in expected:
        subscribe(name)

    if workflow == "catch":
        encounter = SimpleNamespace(creature=SimpleNamespace(name="Example"))
        monkeypatch.setattr(creatures, "roll_encounter", lambda: encounter)
        monkeypatch.setattr(creatures, "attempt_catch", lambda *a, **kw: True)
        monkeypatch.setattr(creatures.db, "get_game_xp", AsyncMock(return_value={}))
        monkeypatch.setattr(creatures.db, "get_creature_collection", AsyncMock(return_value={}))
        record = AsyncMock()
        monkeypatch.setattr(creatures.db, "record_creature_catch", record)
        result = await creatures.catch(42, 7)
        assert result.caught and result.is_new and result.leveled_up
        record.assert_awaited_once()
    elif workflow == "harvest":
        monkeypatch.setattr(mining.db, "get_mining_inventory", AsyncMock(return_value={}))
        await mining.harvest(42, 7)
    elif workflow == "collect":
        monkeypatch.setattr(farm, "_read_farm", AsyncMock(return_value=(1, 3, 100, 1)))
        monkeypatch.setattr(farm.db, "set_chicken_farm", AsyncMock())
        monkeypatch.setattr(farm.economy_service, "credit_in_txn", AsyncMock(return_value=50))
        await farm.collect(42, 7)
    else:
        monkeypatch.setattr(fishing.db, "record_catch", AsyncMock(return_value=None))
        for name in ("roll_bonus_catch", "roll_pearl_drop", "roll_coral_drop"):
            monkeypatch.setattr(fishing, name, lambda *args, **kwargs: False)
        catch = SimpleNamespace(species=SimpleNamespace(name="trout", size_rank=1), weight=1)
        cast = SimpleNamespace(catch=catch, level_before=1, double_catch_chance=0, venue=None)
        await fishing.commit_catch(42, 7, cast)
    assert trace == expected
    assert all(stats["ok"] == 1 for stats in bus.delivery_stats().values())


async def test_nested_turn_drains_committed_callbacks_even_if_render_fails():
    trace = []

    async def notify(name):
        trace.append(name)
        if name == "first":
            raise RuntimeError("emit failed")

    @member_turns.one_at_a_time
    async def inner(user_id, guild_id):
        for name in ("first", "second"):
            await member_turns.after_turn(guild_id, user_id, notify, name)

    @member_turns.one_at_a_time
    async def outer(user_id, guild_id):
        await inner(user_id, guild_id)
        assert not trace
        raise ValueError("render failed")

    with pytest.raises(ValueError, match="render failed"):
        await outer(42, 7)
    assert trace == ["first", "second"]


async def test_cancelled_waiter_and_child_cannot_take_over_deliveries():
    release = asyncio.Event()
    entered = asyncio.Event()
    seen = []

    async def note(value):
        seen.append((value, asyncio.current_task()))

    @member_turns.one_at_a_time
    async def act(user_id, guild_id):
        await member_turns.after_turn(guild_id, user_id, note, "owner")
        entered.set()
        await release.wait()

    owner = asyncio.create_task(act(42, 7))
    await entered.wait()
    waiter = asyncio.create_task(act(42, 7))
    await asyncio.sleep(0)
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter
    child = asyncio.create_task(member_turns.after_turn(7, 42, note, "child"))
    await child
    assert seen == [("child", child)]
    release.set()
    await owner
    assert seen == [("child", child), ("owner", owner)]


async def test_cancelled_delivery_neither_keeps_turn_nor_replays():
    entered = asyncio.Event()
    attempts = []

    async def notify():
        attempts.append(1)
        entered.set()
        await asyncio.Event().wait()

    @member_turns.one_at_a_time
    async def act(user_id, guild_id, post):
        if post:
            await member_turns.after_turn(guild_id, user_id, notify)

    sending = asyncio.create_task(act(42, 7, True))
    await entered.wait()
    await asyncio.wait_for(act(42, 7, False), timeout=1)
    sending.cancel()
    with pytest.raises(asyncio.CancelledError):
        await sending
    await asyncio.wait_for(act(42, 7, False), timeout=1)
    assert attempts == [1]

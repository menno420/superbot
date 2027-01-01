"""Adventures through departures, unreadable saves, older saves and races.

Real buttons, the real persistence layer and a real Postgres.
"""

from __future__ import annotations

import asyncio
import json
import os
import random
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio

from services import adventure_service as service
from services.adventure_service import AdventureError
from tests.unit.cogs.test_adventure import (
    ANN,
    BOB,
    EVE,
    GUILD,
    World,
    _begin,
    _id,
    _invite,
    _user,
)
from utils.db import adventure as db
from utils.db import pool
from views.adventure import menu

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"),
    reason="DATABASE_URL unset — real-Postgres test",
)


async def _wipe() -> None:
    await db.delete_for_guild(GUILD)
    await pool.execute("DELETE FROM game_xp WHERE guild_id=$1", (GUILD,))


@pytest_asyncio.fixture
async def world(monkeypatch):
    monkeypatch.setattr(menu, "members_can_start", AsyncMock(return_value=True))
    monkeypatch.setattr(service, "_dice", random.Random(4))
    await pool.init()
    await _wipe()
    try:
        yield World()
    finally:
        await _wipe()
        await pool.close()


def _gone(user_id: int) -> SimpleNamespace:
    return SimpleNamespace(guild_id=GUILD, user=_user(user_id))


async def _leaves_server(world: World, user_id: int) -> None:
    listener = getattr(world.cog, "on_raw_member_remove", None)
    if listener is not None:
        await listener(_gone(user_id))


async def test_a_member_who_leaves_the_server_does_not_hold_up_the_party(world):
    adventure_id = await _begin(world, ANN, BOB, pace="relaxed")
    await world.click(ANN, "Study the seal")

    await _leaves_server(world, BOB)

    game = await service.get(adventure_id)
    assert game.state.turn == 2  # not a day of waiting for somebody who is gone
    assert [p.user_id for p in game.party] == [ANN]
    assert len(await db.turns(adventure_id)) == 1
    assert game.shown == game.revision


async def test_a_member_who_leaves_the_server_frees_their_seat_in_a_lobby(world):
    adventure_id = await _invite(world)
    await world.click(ANN, "Warrior", world.channel)
    await world.click(BOB, "Mage", world.channel)

    await _leaves_server(world, BOB)

    game = await service.get(adventure_id)
    assert [p.user_id for p in game.party] == [ANN]
    assert "1 of 4" in world.channel.newest.embed.description


async def test_a_solo_adventure_is_kept_for_who_comes_back(world):
    adventure_id = await _begin(world, ANN)

    await _leaves_server(world, ANN)

    game = await service.get(adventure_id)
    assert game.status == service.ACTIVE
    assert [p.user_id for p in game.party] == [ANN]


async def _break_save(adventure_id: int) -> dict:
    """What a newer bot with one more field would leave behind after a rollback."""
    row = await db.get(adventure_id)
    state = row["state"]
    state["heroes"][0]["mount"] = "goat"
    await pool.execute(
        "UPDATE adventures SET state=$2 WHERE id=$1",
        (adventure_id, state),
    )
    return state


async def test_one_unreadable_save_does_not_break_my_adventures(world):
    broken = await _begin(world, ANN)
    healthy = await _invite(world)
    saved = await _break_save(broken)

    games = await service.mine(GUILD, ANN)

    assert [g.id for g in games] == [broken, healthy]
    assert menu.mine_embed(games, {}, viewer=ANN).description
    assert (await db.get(broken))["state"] == saved


async def test_a_press_on_an_unreadable_save_says_so_and_changes_nothing(world):
    adventure_id = await _begin(world, ANN)
    button = _id(world.thread.newest, "Study the seal")
    saved = await _break_save(adventure_id)
    before = await db.get(adventure_id)

    said = await world.press(ANN, button, world.thread)

    assert "can't read" in said[0]
    with pytest.raises(AdventureError):
        await service.stop(adventure_id, ANN, is_staff=False)
    after = await db.get(adventure_id)
    assert after["state"] == saved
    assert (after["status"], after["revision"]) == ("active", before["revision"])


# --------------------------------------------------- what already has to hold


async def test_an_older_save_without_newer_fields_still_plays(world):
    adventure_id = await _begin(world, ANN, BOB)
    button = _id(world.thread.newest, "Study the seal")
    state = (await db.get(adventure_id))["state"]
    for name in ("planned", "onward", "version", "items", "events", "ending", "foe"):
        state.pop(name, None)
    for hero in state["heroes"]:
        for name in ("lowest", "spell", "perks", "moves", "status", "rest", "is_gone"):
            hero.pop(name, None)
    await pool.execute(
        "UPDATE adventures SET state=$2 WHERE id=$1",
        (adventure_id, json.loads(json.dumps(state))),
    )
    world.restart()

    await world.press(ANN, button, world.thread)
    await world.press(BOB, button, world.thread)

    assert (await service.get(adventure_id)).state.turn == 2


async def test_many_presses_at_once_count_once(world):
    """More presses than the pool has connections, votes changing all the time."""
    adventure_id = await _invite(world)
    results = await asyncio.gather(
        *(service.join(adventure_id, uid, "mage") for uid in range(10, 24)),
        return_exceptions=True,
    )
    assert sum(not isinstance(r, Exception) for r in results) == 4
    assert all(isinstance(r, AdventureError) for r in results if isinstance(r, Exception))
    party = [p.user_id for p in (await service.get(adventure_id)).party]
    await service.begin(adventure_id, ANN)
    game = await service.get(adventure_id)
    keys = [o.key for o in game.scene.options]

    await asyncio.wait_for(
        asyncio.gather(
            *(
                service.choose(adventure_id, 1, uid, keys[n % len(keys)])
                for n in range(6)
                for uid in party
            ),
            *(service.time_is_up(adventure_id) for _ in range(5)),
            return_exceptions=True,
        ),
        20,
    )

    turns = await db.turns(adventure_id)
    assert [t["turn"] for t in turns] == [1]
    assert (await service.get(adventure_id)).state.turn == 2
    # Five XP for each roll in the journal: rewarded once, not once per press.
    rolls = [e for e in turns[0]["events"] if e["kind"] == "roll"]
    row = await pool.fetchone(
        "SELECT COALESCE(SUM(xp), 0) AS xp FROM game_xp WHERE guild_id=$1",
        (GUILD,),
    )
    assert int(row["xp"]) == 5 * len(rolls)


async def test_a_restart_after_the_deadline_resolves_the_turn_once(world):
    adventure_id = await _begin(world, ANN, BOB)
    await world.click(ANN, "Study the seal")
    await pool.execute(
        "UPDATE adventures SET deadline=NOW() - INTERVAL '1 hour' WHERE id=$1",
        (adventure_id,),
    )
    world.restart()
    other = World()
    other.bot, other.places = world.bot, world.places
    other.restart()

    await asyncio.gather(world.cog.look_around(), other.cog.look_around())

    assert [t["turn"] for t in await db.turns(adventure_id)] == [1]
    assert (await service.get(adventure_id)).state.turn == 2
    with pytest.raises(AdventureError, match="not in this adventure"):
        await service.choose(adventure_id, 2, EVE, "study")

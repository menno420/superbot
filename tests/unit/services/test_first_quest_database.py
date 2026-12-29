"""Real-Postgres test of the first quest's progress query.

Every row is written by the function the owning game uses, then read back with
``utils.db.first_quest``. So the test fails if a column name, an id type or a
status value in the query does not match what the games really store. Skips
without ``DATABASE_URL`` (CI runs no Postgres), like the other real-database
suites.
"""

from __future__ import annotations

import datetime
import os

import asyncpg
import pytest
import pytest_asyncio

from utils.db import adventure, adventurer_start, first_quest, game_runs, pool, scores
from utils.db.games import (
    creature_battles,
    creatures,
    deathmatch,
    fishing,
    game_xp,
    mining_grid,
    player_characters,
)

_GUILD = 991_000_000_000_000_000
_USER = 991_000_000_000_000_001
_OTHER = 991_000_000_000_000_002

_TABLES = (
    "player_characters",
    "adventurers",
    "score_totals",
    "mining_discovered",
    "fishing_catch_log",
    "creature_collection_log",
    "deathmatch_stats",
    "game_xp",
    "creature_battle_record",
    "game_runs",
    "adventures",  # its players go with it
)


async def _sweep() -> None:
    for table in _TABLES:
        await pool.execute(f"DELETE FROM {table} WHERE guild_id >= $1", (_GUILD,))


@pytest_asyncio.fixture
async def quest_db():
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL unset — real-Postgres integration test skipped (CI)")
    try:
        await pool.init()
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(
            f"Postgres unreachable ({type(exc).__name__}) — integration test skipped",
        )
    await _sweep()
    try:
        yield pool
    finally:
        await _sweep()
        await pool.close()


async def _adventure(status: str, *, gone: bool = False) -> None:
    async with pool.transaction() as conn:
        adventure_id = await adventure.insert(
            guild_id=_GUILD,
            channel_id=5,
            host_id=_USER,
            story="cave",
            level=1,
            pace="live",
            deadline=datetime.datetime.now(datetime.timezone.utc),
            conn=conn,
        )
        await adventure.put_player(adventure_id, _USER, "warrior", conn=conn)
        await adventure.save(
            adventure_id,
            status=status,
            state=None,
            ending=None,
            note="",
            deadline=None,
            conn=conn,
        )
        if gone:
            await pool.execute(
                "UPDATE adventure_players SET is_gone=TRUE WHERE adventure_id=$1",
                (adventure_id,),
                conn=conn,
            )


async def _done(user_id: int = _USER) -> frozenset[str]:
    return await first_quest.steps_done(user_id, _GUILD)


async def test_a_new_member_has_done_nothing(quest_db):
    assert await _done() == frozenset()


async def test_each_game_row_finishes_its_own_step(quest_db):
    async with pool.transaction() as conn:
        await player_characters.set_character(
            _USER,
            _GUILD,
            "miner",
            changes=1,
            conn=conn,
        )
    assert await _done() == {"hero"}

    await scores.add(_GUILD, _USER, "ores", "iron", 2, datetime.date(2026, 12, 29))
    assert await _done() == {"hero", "mine"}

    await fishing.record_catch(_USER, _GUILD, "carp", 1.0)
    assert await _done() == {"hero", "mine", "fish"}

    await creatures.record_creature_catch(_USER, _GUILD, "emberling")
    assert await _done() == {"hero", "mine", "fish", "catch"}

    await _adventure("finished")
    assert await _done() == {"hero", "mine", "fish", "catch", "fight"}
    assert await _done(_OTHER) == frozenset()  # nobody else's


async def test_the_start_for_new_members_counts_as_a_chosen_hero(quest_db):
    assert await adventurer_start.add_adventurer(_GUILD, _USER)
    assert await _done() == {"hero"}


async def test_a_dug_cell_counts_as_mining_without_any_ore(quest_db):
    await mining_grid.mark_discovered(str(_USER), _GUILD, 0, 1, 0)
    assert await _done() == {"mine"}


@pytest.mark.parametrize(
    "status, gone",
    [
        ("lobby", False),
        ("active", False),
        ("paused", False),
        ("cancelled", False),
        ("finished", True),
    ],
)
async def test_an_adventure_not_played_to_the_end_is_not_a_fight(
    quest_db,
    status,
    gone,
):
    await _adventure(status, gone=gone)
    assert await _done() == frozenset()


async def test_every_other_way_to_have_fought(quest_db):
    async def _duel_xp():
        await game_xp.add_game_xp(
            _USER,
            _GUILD,
            "duel",
            5,
            day=datetime.date(2026, 12, 29),
        )

    for fight in (
        lambda: deathmatch.update_deathmatch(_USER, _OTHER, _GUILD),
        lambda: deathmatch.update_deathmatch(_OTHER, _USER, _GUILD),
        lambda: creature_battles.record_battle_outcome(_USER, _OTHER, _GUILD),
        lambda: game_runs.keep_best(_GUILD, "deathmatch", _USER, 1, 1),
        _duel_xp,
    ):
        await _sweep()
        await fight()
        assert await _done() == {"fight"}

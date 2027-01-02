"""Real-Postgres test of the first quest's progress query.

Every row is written by the function the owning game uses, then read back with
``utils.db.first_quest``. So the test fails if a column name, an id type or a
status value in the query does not match what the games really store. Requires an explicitly disposable
PostgreSQL database, as provided by the RPG CI job.
"""

from __future__ import annotations

import datetime
import os

import pytest
import pytest_asyncio

from utils import db as database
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
        await pool.execute(f"DELETE FROM {table} WHERE guild_id = $1", (_GUILD,))


@pytest_asyncio.fixture
async def quest_db():
    if os.environ.get("REQUIRE_POSTGRES") != "1":
        pytest.skip("Disposable PostgreSQL integration test")
    if os.environ.get("RPG_DISPOSABLE_DATABASE") != "1":
        pytest.fail("Set RPG_DISPOSABLE_DATABASE=1 only for a disposable database")
    if not os.environ.get("DATABASE_URL"):
        pytest.fail("Missing disposable DATABASE_URL")
    await database.init()
    try:
        await _sweep()
        yield pool
    finally:
        try:
            await _sweep()
        finally:
            await database.close()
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


async def test_real_character_and_titles_across_members_and_servers(quest_db):
    from views.mining.character_panel import build_character_card
    from views.mining.titles_panel import build_titles_embed

    await _adventure("finished")
    for user, guild, owns in (
        (_USER, _GUILD, True),
        (_OTHER, _GUILD, False),
        (_USER, _GUILD + 1, False),
    ):
        card, file = await build_character_card(user, guild, name="Test hero")
        if file is not None:
            file.close()
        story = next(field.value for field in card.fields if "Story so far" in field.name)
        assert ("**1** adventure finished" in story) is owns
        titles = await build_titles_embed(user, guild)
        earned = [f.value for f in titles.fields if f.name.startswith("Earned")]
        assert any("the Adventurer" in line for line in earned) is owns


@pytest_asyncio.fixture
async def station_schema(monkeypatch):
    """Use only the disposable PostgreSQL job and isolate both pool connections."""
    from pathlib import Path
    from uuid import uuid4

    import asyncpg

    from utils.db.codec import init_connection

    if os.environ.get("REQUIRE_POSTGRES") != "1":
        pytest.skip("Disposable PostgreSQL integration test")
    dsn = os.environ.get("DATABASE_URL")
    if os.environ.get("RPG_DISPOSABLE_DATABASE") != "1" or not dsn:
        pytest.fail("A disposable RPG database is required")
    migrations = Path(__file__).resolve().parents[3] / "disbot" / "migrations"
    schema = "station_" + uuid4().hex
    async with asyncpg.create_pool(
        dsn, min_size=1, max_size=1, init=init_connection,
    ) as admin:
        await admin.execute(f"CREATE SCHEMA {schema}")
        try:
            async with asyncpg.create_pool(
                dsn, min_size=2, max_size=2, init=init_connection,
                server_settings={"search_path": schema},
            ) as isolated:
                assert await isolated.fetchval("SELECT current_schema()") == schema
                for filename in (
                    "122_adventure.sql",
                    "146_adventure_station.sql",
                    "146_adventure_station.sql",  # repeatable on startup
                ):
                    await isolated.execute((migrations / filename).read_text(encoding="utf-8"))
                monkeypatch.setattr(pool, "get", lambda: isolated)
                yield
        finally:
            await admin.execute(f"DROP SCHEMA {schema} CASCADE")


async def test_station_roster_pause_commit_and_recovery(station_schema):
    """Check actual SQL, concurrent presses, pinned builds and privacy erasure."""
    import asyncio

    from services import adventure_station as station
    from services.adventure.concept import Concept
    from utils.db import adventure_station as db

    channel = 991_000_000_000_000_007

    async def character(user, hero, seen):
        roster = await station.load_roster(_GUILD, user)
        assert roster.version == seen
        ws = roster.workshop
        concept = Concept(
            "Wisp", hero, "A travelling farmer.",
            {"might": 100, "agility": 0, "wits": 0, "heart": 0},
        )
        ws.edit(_GUILD, user, 1, concept, seen=seen)
        ws.review_basic(_GUILD, user, 1, seen=seen + 1)
        ws.confirm(_GUILD, user, 1, seen=seen + 1)
        roster.selected = 1
        await station.save_roster(roster)
        assert roster.version == seen + 1

    stale = await station.load_roster(_GUILD, _USER)
    await character(_USER, "mage", 0)
    with pytest.raises(ValueError):
        await station.save_roster(stale)
    await character(_OTHER, "scout", 0)
    assert (await station.load_roster(_GUILD + 1, _USER)).selected is None

    lobby = await station.manage(_GUILD, channel, _USER, (0, 0), "invite")
    assert lobby["status"] == "lobby"
    stale = await station.load_roster(_GUILD, _USER)
    await character(_USER, "warrior", 1)
    with pytest.raises(ValueError):
        await station.save_roster(stale)
    joined = await station.manage(_GUILD, channel, _OTHER, station.key(lobby), "join")
    old = station.Session(_GUILD, channel, station.key(joined))
    with pytest.raises(ValueError):
        await old.load(_USER + 50)
    game = await old.load(_USER)
    assert game.state.hero(_USER).kind == "mage"  # revision pinned at invitation
    assert game.state.hero(_OTHER).kind == "scout"
    receipt = game.save()
    assert await old.reserve(_USER, 1, receipt)
    assert not await old.reserve(_USER, 1, receipt)
    paused = await station.manage(_GUILD, channel, _OTHER, old.expected, "pause")
    assert paused["status"] == "paused"
    with pytest.raises(ValueError):
        await old.load(_USER)
    active = await station.manage(_GUILD, channel, _USER, station.key(paused), "resume")
    session = station.Session(_GUILD, channel, station.key(active))
    assert (await session.load(_OTHER)).save() == receipt
    game.confirm(_GUILD, _USER, game.quick(_GUILD, _USER, "escape"))
    with pytest.raises(ValueError):
        await old.commit(_USER, game, receipt)
    results = await asyncio.gather(
        session.commit(_USER, game, receipt), session.commit(_USER, game, receipt)
    )
    assert sorted(results) == [False, True]
    assert not await session.reserve(_OTHER, 5, receipt)
    for player in (_OTHER, _USER):
        game = await session.load(player)
        assert game.actor == player
        receipt = game.save()
        game.confirm(_GUILD, player, game.quick(_GUILD, player, "escape"))
        assert await session.commit(player, game, receipt)
    recovered = await session.load(_OTHER)
    assert recovered.state.ending and recovered.revision == 3
    assert (await station.find(_GUILD, channel))["status"] == "done"
    await db.clear(_GUILD, _OTHER)
    assert await station.find(_GUILD, channel) is None
    assert (await station.load_roster(_GUILD, _USER)).version == 2

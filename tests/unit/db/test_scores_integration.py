"""The scorebook against a real Postgres (skipped without ``DATABASE_URL``)."""

from __future__ import annotations

import asyncio
import os
from datetime import date
from pathlib import Path

import asyncpg
import pytest
import pytest_asyncio

from utils.db import pool, scores

_GUILD = 9_000_000_000_000_000_116
_OTHER = _GUILD + 1
_MIGRATION = (
    Path(__file__).parents[3] / "disbot" / "migrations" / "116_scorebook.sql"
)
_SOURCES = (
    "xp",
    "job_progress",
    "game_xp",
    "fishing_catch_log",
    "mining_inventory",
    "mining_vault",
    "quiz_scores",
    "user_visibility_overrides",
)


async def _sweep() -> None:
    for guild in (_GUILD, _OTHER):
        await scores.delete_for_guild(guild)
        for table in _SOURCES:
            await pool.get().execute(f"DELETE FROM {table} WHERE guild_id=$1", guild)


@pytest_asyncio.fixture
async def database():
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL unset — real-Postgres integration test skipped (CI)")
    try:
        await pool.init()
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"Postgres unreachable ({type(exc).__name__}) — skipped")
    await _sweep()
    try:
        yield pool.get()
    finally:
        await _sweep()
        await pool.close()


@pytest.mark.asyncio
async def test_days_and_totals_add_up_per_detail(database):
    monday, sunday = date(2026, 12, 21), date(2026, 12, 20)
    await scores.add(_GUILD, 1, "fish", "pike", 2, sunday)
    await scores.add(_GUILD, 1, "fish", "pike", 1, monday)
    await scores.add(_GUILD, 1, "fish", "carp", 1, monday)
    await scores.add(_GUILD, 2, "fish", "carp", 3, monday)
    await scores.add(_OTHER, 3, "fish", "carp", 99, monday)
    assert await scores.ranking(_GUILD, "fish", None, None) == [(1, 4), (2, 3)]
    assert await scores.ranking(_GUILD, "fish", None, monday) == [(2, 3), (1, 2)]
    assert await scores.ranking(_GUILD, "fish", "pike", monday) == [(1, 1)]
    assert await scores.details(_GUILD, "fish", 1) == ["carp"]
    await scores.delete_days_before(monday)
    assert await scores.ranking(_GUILD, "fish", None, sunday) == [(2, 3), (1, 2)]
    assert await scores.ranking(_GUILD, "fish", None, None) == [(1, 4), (2, 3)]


@pytest.mark.asyncio
async def test_a_rolled_back_action_scores_nothing(database):
    with pytest.raises(RuntimeError):
        async with pool.transaction() as conn:
            await scores.add(_GUILD, 1, "eggs", "", 5, date(2026, 12, 23), conn=conn)
            raise RuntimeError
    assert await scores.ranking(_GUILD, "eggs", None, None) == []


@pytest.mark.asyncio
async def test_a_reset_takes_one_member_off_the_named_boards(database):
    today = date(2026, 12, 23)
    for user, stat in ((1, "xp"), (1, "fish"), (2, "xp")):
        await scores.add(_GUILD, user, stat, "", 5, today)
    await scores.delete_for_member(_GUILD, 1, ["xp", "messages"])
    for since in (None, today):
        assert await scores.ranking(_GUILD, "xp", None, since) == [(2, 5)]
        assert await scores.ranking(_GUILD, "fish", None, since) == [(1, 5)]


@pytest.mark.asyncio
async def test_hidden_members(database):
    for user, area, state in (
        (1, "leaderboard", "hidden"),
        (2, "xp", "hidden"),
        (3, "leaderboard", "public"),
    ):
        await database.execute(
            "INSERT INTO user_visibility_overrides "
            "(user_id, guild_id, subsystem, visibility) VALUES ($1, $2, $3, $4)",
            user,
            _GUILD,
            area,
            state,
        )
    assert await scores.hidden_members(_GUILD, ["leaderboard"]) == {1}
    assert await scores.hidden_members(_GUILD, ["leaderboard", "xp"]) == {1, 2}


@pytest.mark.asyncio
async def test_the_migration_takes_over_the_old_counts_once(database):
    run = database.execute
    await run(
        "INSERT INTO xp (user_id, guild_id, xp, messages) VALUES (1, $1, 90, 12)",
        _GUILD,
    )
    await run(
        "INSERT INTO job_progress (user_id, guild_id, job_name, times_worked) "
        "VALUES (1, $1, 'miner', 4), (1, $1, 'chef', 1)",
        _GUILD,
    )
    await run(
        "INSERT INTO fishing_catch_log (user_id, guild_id, species, count) "
        "VALUES (1, $1, 'pike', 6)",
        _GUILD,
    )
    for table in ("mining_inventory", "mining_vault"):
        await run(
            f"INSERT INTO {table} (user_id, guild_id, item_name, quantity) "
            "VALUES ('1', $1, 'iron', 5), ('1', $1, 'wood', 7)",
            _GUILD,
        )
    for _ in range(2):  # running it again must not count anything twice
        await run(_MIGRATION.read_text(encoding="utf-8"))
    expected = {"xp": 90, "messages": 7, "jobs": 5, "fish": 6, "ores": 10}
    for stat, amount in expected.items():
        assert await scores.ranking(_GUILD, stat, None, None) == [(1, amount)], stat


@pytest.mark.asyncio
async def test_a_week_ends_and_is_taken_once(database):
    monday, next_monday = date(2026, 12, 14), date(2026, 12, 21)
    await scores.add(_GUILD, 1, "fish", "pike", 2, monday)
    await scores.add(_GUILD, 1, "fish", "pike", 9, next_monday)
    await scores.add(_GUILD, 2, "fish", "pike", 3, date(2026, 12, 20))
    assert await scores.ranking(_GUILD, "fish", None, monday, next_monday) == [
        (2, 3),
        (1, 2),
    ]
    assert _GUILD not in await scores.posted_winners(monday)
    taken = await asyncio.gather(
        *(scores.claim_winners(_GUILD, monday) for _ in range(5)),
    )
    assert sorted(taken) == [False] * 4 + [True]
    assert _GUILD in await scores.posted_winners(monday)
    assert await scores.claim_winners(_GUILD, next_monday)
    await scores.delete_for_guild(_GUILD)
    assert _GUILD not in await scores.posted_winners(monday)

"""Migration 121 fills the earned coins from the audit log (needs Postgres)."""

from __future__ import annotations

import os
from pathlib import Path

import asyncpg
import pytest
import pytest_asyncio

from services import score_service
from utils.db import pool, scores

_GUILD = 9_000_000_000_000_000_121
_SQL = (
    Path(__file__).parents[3] / "disbot" / "migrations" / "121_coins_earned.sql"
).read_text(encoding="utf-8")


def test_it_counts_the_same_reasons_as_the_live_board():
    for reason in score_service._EARNED:
        assert f"reason LIKE '{reason}%'" in _SQL
    assert _SQL.count("reason LIKE") == len(score_service._EARNED)


async def _sweep() -> None:
    await scores.delete_for_guild(_GUILD)
    for table in ("xp", "economy_audit_log"):
        await pool.get().execute(f"DELETE FROM {table} WHERE guild_id=$1", _GUILD)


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


async def _member(database, user: int, coins: int, *log: tuple[int, int, str]) -> None:
    """A member with these coins now; the log is (delta, balance after, reason)."""
    await database.execute(
        "INSERT INTO xp (user_id, guild_id, coins) VALUES ($1, $2, $3)",
        user,
        _GUILD,
        coins,
    )
    for delta, after, reason in log:
        await database.execute(
            "INSERT INTO economy_audit_log "
            "(guild_id, user_id, delta, new_balance, reason) "
            "VALUES ($1, $2, $3, $4, $5)",
            _GUILD,
            user,
            delta,
            after,
            reason,
        )


@pytest.mark.asyncio
async def test_what_counts_as_earned(database):
    # Spending costs nothing, a bet that was won earns nothing.
    await _member(
        database,
        1,
        15,
        (100, 100, "work:cook"),
        (-95, 5, "mining:buy_gear"),
        (400, 405, "blackjack:solo_win"),
        (-400, 5, "blackjack:solo_bet"),
        (10, 15, "daily"),
    )
    # Had 70 when the log began.
    await _member(database, 2, 90, (20, 90, "mining:sell_ore"))
    # Never in the log: what they have is all anybody knows.
    await _member(database, 3, 40)
    # Spent everything, then worked on: not a reset.
    await _member(
        database,
        4,
        30,
        (50, 50, "work:cook"),
        (-50, 0, "mining:buy_gear"),
        (30, 30, "work:cook"),
    )
    # Reset by staff at 500, earned 5 since.
    await _member(database, 5, 5, (500, 500, "daily"), (5, 5, "daily"))
    # Reset by staff, nothing since. Only gifts: not earned.
    await _member(database, 6, 0, (500, 500, "daily"))
    await _member(database, 7, 60, (60, 60, "gift"))

    expected = [(1, 110), (2, 90), (4, 80), (3, 40), (5, 5)]
    await database.execute(_SQL)
    assert await scores.ranking(_GUILD, "coins", None, None) == expected
    await database.execute(_SQL)  # twice changes nothing
    assert await scores.ranking(_GUILD, "coins", None, None) == expected

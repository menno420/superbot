"""A staff XP reset leaves the coins alone (needs Postgres)."""

from __future__ import annotations

import os
from unittest.mock import AsyncMock, patch

import asyncpg
import pytest
import pytest_asyncio

from services import score_service, xp_service
from utils import db
from utils.db import pool, scores

_GUILD = 9_000_000_000_000_000_122
_ANN, _BEN = 1, 2


async def _sweep() -> None:
    await scores.delete_for_guild(_GUILD)
    await pool.get().execute("DELETE FROM xp WHERE guild_id=$1", _GUILD)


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
async def test_only_the_xp_of_that_member_goes(database):
    for user in (_ANN, _BEN):
        await database.execute(
            "INSERT INTO xp (user_id, guild_id, xp, level, messages, last_xp, coins) "
            "VALUES ($1, $2, 500, 3, 40, 123, 75)",
            user,
            _GUILD,
        )
        for stat in (score_service.XP, score_service.MESSAGES, score_service.COINS):
            await database.execute(
                "INSERT INTO score_totals (guild_id, user_id, stat, detail, amount) "
                "VALUES ($1, $2, $3, '', 90)",
                _GUILD,
                user,
                stat,
            )

    with (
        patch("services.xp_service.bus.emit", AsyncMock()),
        patch(
            "services.xp_service.emit_audit_action",
            AsyncMock(),
        ),
    ):
        await xp_service.reset(_GUILD, _ANN, source="admin:resetxp")

    ann, ben = await db.get_xp(_ANN, _GUILD), await db.get_xp(_BEN, _GUILD)
    cleared = {"xp": 0, "level": 0, "messages": 0, "last_xp": 0}
    assert {key: ann[key] for key in (*cleared, "coins")} == {**cleared, "coins": 75}
    assert (ben["xp"], ben["coins"]) == (500, 75)
    assert await score_service.ranking(_GUILD, score_service.XP) == [(_BEN, 90)]
    assert await score_service.ranking(_GUILD, score_service.MESSAGES) == [(_BEN, 90)]
    assert sorted(await score_service.ranking(_GUILD, score_service.COINS)) == [
        (_ANN, 90),
        (_BEN, 90),
    ]
    # Earning XP again starts from zero.
    assert await db.add_xp(_ANN, _GUILD, 10, 200) == (10, 0, False)

"""News claims on a real database: one post a day, and one bot that wins."""

import asyncio
import os
from datetime import date

import pytest

from utils import db
from utils.db import pool, whats_new

pytestmark = pytest.mark.skipif(
    not os.environ.get("REQUIRE_POSTGRES"),
    reason="REQUIRE_POSTGRES unset — real-Postgres test",
)

GUILD = 1398000000000990021


async def _clear():
    await pool.execute("DELETE FROM whats_new_seen WHERE guild_id = $1", (GUILD,))


async def test_claims():
    today, tomorrow = date(2026, 12, 26), date(2026, 12, 27)
    await db.init()
    try:
        await _clear()

        async def claim(day, post, skip=()):
            return await whats_new.claim(GUILD, post=post, skip=skip, today=day)

        # The first time everything counts as had.
        assert await claim(today, ["a"]) == []
        await whats_new.begin(GUILD, ["a", "b"])
        # Two bots at once: one gets it all, the other nothing.
        both = await asyncio.gather(claim(today, ["a", "c", "d"]), claim(today, ["a", "c", "d"]))
        assert sorted(both, key=len) == [[], both[0] or both[1]]
        assert sorted(both[0] + both[1]) == ["c", "d"]
        # One post a day, and what was skipped stays skipped.
        assert await claim(today, ["e"]) == []
        assert await claim(tomorrow, ["e"], ["f"]) == ["e"]
        assert await claim(date(2026, 12, 28), ["f"]) == []
    finally:
        await _clear()
        await db.close()

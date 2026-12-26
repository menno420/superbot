"""Portraits on a real database: one each, and no new one while a report waits."""

import os

import pytest

from utils import db
from utils.db import member_portraits, pool

pytestmark = pytest.mark.skipif(
    not os.environ.get("REQUIRE_POSTGRES"),
    reason="REQUIRE_POSTGRES unset — real-Postgres test",
)

GUILD = 1398000000000990022


async def test_portraits():
    await db.init()
    try:
        await pool.execute("DELETE FROM member_portraits WHERE guild_id=$1", (GUILD,))
        assert await member_portraits.put(GUILD, 5, b"one")
        assert await member_portraits.put(GUILD, 5, b"two")
        row = await member_portraits.get(GUILD, 5)
        assert bytes(row["image"]) == b"two" and row["reported_by"] is None
        assert await member_portraits.set_report(GUILD, 5, 9)
        assert not await member_portraits.set_report(GUILD, 5, 8)
        assert not await member_portraits.put(GUILD, 5, b"three")
        assert await member_portraits.set_report(GUILD, 5, None)
        assert await member_portraits.put(GUILD, 6, b"x")
        assert await member_portraits.delete(GUILD, 5)
        assert await member_portraits.get(GUILD, 5) is None
        assert await member_portraits.delete_portraits_of_guild(GUILD) == 1
    finally:
        await pool.execute("DELETE FROM member_portraits WHERE guild_id=$1", (GUILD,))
        await db.close()

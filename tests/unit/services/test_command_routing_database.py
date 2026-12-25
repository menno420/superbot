"""Several choices for one place, saved and put back on a real database."""

import os

import pytest

from core.runtime import guild_config
from services import command_routing
from utils import db
from utils.db import command_routing as rows
from utils.db import pool

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"),
    reason="DATABASE_URL unset — real-Postgres test",
)

GUILD, HERE, OTHER = 1398000000000990001, 1398000000000990002, 1398000000000990003


async def _saved():
    return {
        (r["scope_type"], r["scope_id"], r["cog_name"]): r["enabled"]
        for r in await rows.list_for_guild(GUILD)
    }


async def test_a_place_is_saved_put_back_and_never_half_changed():
    guild_config._reset_for_tests()
    await db.init()
    try:
        await pool.execute("DELETE FROM command_routing_policy WHERE guild_id = $1", (GUILD,))
        await rows.set_one(GUILD, "guild", None, "farm", False, 7)
        await rows.set_one(GUILD, "channel", OTHER, "mining", False, 7)
        await rows.set_one(GUILD, "channel", HERE, "BTD6OpsCog", False, 7)
        await rows.set_one(GUILD, "channel", HERE, "quiz", True, 7)
        start = await _saved()

        async def choose(choices):
            return await command_routing.set_place(
                guild_id=GUILD,
                scope_type="channel",
                scope_id=HERE,
                choices=choices,
                actor_id=7,
            )

        done = await choose({"mining": True, "quiz": False, "BTD6OpsCog": None})
        assert done.before == {"mining": None, "quiz": True, "BTD6OpsCog": False}
        changed = {k: v for k, v in start.items() if k[1:] != (HERE, "BTD6OpsCog")}
        changed[("channel", HERE, "quiz")] = False
        changed[("channel", HERE, "mining")] = True
        assert await _saved() == changed

        # A failure halfway leaves the place as it was.
        with pytest.raises(Exception, match="null value"):
            await rows.replace_in_scope(
                guild_id=GUILD,
                scope_type="channel",
                scope_id=HERE,
                remove=["quiz"],
                choices={"fishing": None},
                actor_id=7,
            )
        assert await _saved() == changed

        await choose(done.before)
        assert await _saved() == start
        await pool.execute("DELETE FROM command_routing_policy WHERE guild_id = $1", (GUILD,))
    finally:
        await db.close()
        guild_config._reset_for_tests()

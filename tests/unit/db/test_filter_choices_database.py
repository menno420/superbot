"""Filter choices on a real database: saved, read back after a restart, and undone."""

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services import command_routing, filter_places, message_filters
from utils import db
from utils.db import pool

pytestmark = pytest.mark.skipif(
    not os.environ.get("REQUIRE_POSTGRES"),
    reason="REQUIRE_POSTGRES unset — real-Postgres test",
)

GUILD = 1398000000000990031
# Real ids do not fit in 32 bits, which went wrong here once.
CHANNEL, CATEGORY = 1398000000000990032, 1398000000000990033


async def _clear():
    await pool.execute(
        "DELETE FROM command_routing_policy WHERE guild_id = $1", (GUILD,)
    )
    await pool.execute("DELETE FROM filter_place_values WHERE guild_id = $1", (GUILD,))
    command_routing._forget(GUILD)


async def test_choices_are_kept_and_undone(monkeypatch):
    monkeypatch.setattr(command_routing, "emit_audit_action", AsyncMock())
    monkeypatch.setattr(filter_places, "emit_audit_action", AsyncMock())
    guild, member = SimpleNamespace(id=GUILD), SimpleNamespace(id=1)

    async def choose(scope, place, choices):
        before, _ = await message_filters.choose(
            guild, member, scope_type=scope, scope_id=place, choices=choices
        )
        command_routing._forget(GUILD)  # as after a restart: nothing remembered
        return before

    async def works(key, channel=CHANNEL):
        return message_filters.decide(
            key,
            server_on=True,
            rules=await command_routing.get_filter_rules(GUILD),
            channel_id=channel,
            category_id=CATEGORY,
        ).on

    await db.init()
    try:
        await _clear()
        assert await choose("category", CATEGORY, {"caps": False}) == {"caps": None}
        assert await choose("channel", CHANNEL, {"caps": True}) == {"caps": None}
        assert await works("caps") is True
        assert await works("caps", channel=1) is False
        assert await works("invites") is True
        # A choice about a feature in the same channel is something else.
        await command_routing.set_place(
            guild_id=GUILD,
            scope_type="channel",
            scope_id=CHANNEL,
            choices={"mining": False},
            actor_id=1,
        )
        command_routing._forget(GUILD)
        assert (await command_routing.get_rules(GUILD)) == {
            ("channel", CHANNEL): {"mining": False}
        }
        undo = await choose("channel", CHANNEL, {"caps": None})
        assert undo == {"caps": True}
        assert await works("caps") is False
        await choose("channel", CHANNEL, undo)
        assert await works("caps") is True
        # Its own numbers live next to the choices, and are read back after a restart.
        async def own(**values):
            before = await message_filters.set_values(
                guild, member, scope_type="channel", scope_id=CHANNEL, values=values
            )
            filter_places._values.invalidate(GUILD)
            return before

        assert await own(spam_count=10, spam_action="staff") == {
            "spam_count": None,
            "spam_action": None,
        }
        assert await own(spam_count=None) == {"spam_count": 10}
        assert await filter_places.values_of(GUILD) == {
            ("channel", CHANNEL): {"spam_action": "staff"}
        }
        # The channel is deleted in Discord: its choices go, those of the category stay.
        assert await command_routing.forget_places(GUILD, [CHANNEL]) == 3
        assert await command_routing.get_filter_rules(GUILD) == {
            ("category", CATEGORY): {"filter:caps": False}
        }
    finally:
        await _clear()
        await db.close()

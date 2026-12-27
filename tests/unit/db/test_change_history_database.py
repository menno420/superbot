"""The history on a real database: what was there before, a page, and an undo."""

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services import change_history, command_routing
from utils import db
from utils.db import change_history as table
from utils.db import pool

pytestmark = pytest.mark.skipif(
    not os.environ.get("REQUIRE_POSTGRES"),
    reason="REQUIRE_POSTGRES unset — real-Postgres test",
)

GUILD, CHANNEL = 1398000000000990041, 1398000000000990042


async def _clear():
    for name in ("change_history", "command_routing_policy", "settings_mutation_audit"):
        await pool.execute(f"DELETE FROM {name} WHERE guild_id = $1", (GUILD,))  # noqa: S608
    command_routing._forget(GUILD)


async def test_a_change_is_kept_put_back_and_put_back_again(monkeypatch):
    from core.events import bus

    monkeypatch.setattr(bus, "emit", AsyncMock())
    channel = SimpleNamespace(id=CHANNEL, name="memes", type="text", category_id=None)
    guild = SimpleNamespace(
        id=GUILD, me=None, get_channel={CHANNEL: channel}.get,
        get_member=lambda _i: None, get_role=lambda _i: None,
    )
    member = SimpleNamespace(id=8)
    await db.init()
    try:
        await _clear()
        await command_routing.set_place(
            guild_id=GUILD, scope_type="channel", scope_id=CHANNEL,
            choices={"filter:caps": False}, actor_id=8, what="filters",
        )
        (first,) = (await change_history.entries(guild))["entries"]
        assert first["title"] == "Automatic filters in #memes" and first["undone"] is None

        await change_history.undo(guild, member, int(first["id"]))
        assert await command_routing.get_filter_rules(GUILD) == {}
        second, first = (await change_history.entries(guild))["entries"]
        assert second["is_undo"] and first["undone"]["who"] == "somebody who left"

        # An undo is a change like any other, so that can go back too.
        await change_history.undo(guild, member, int(second["id"]))
        assert (await command_routing.get_filter_rules(GUILD))[("channel", CHANNEL)] == {
            "filter:caps": False
        }
        assert len(await table.page(GUILD, topic="filters", actor_id=8, older_than=None, limit=9)) == 3
        assert await table.page(GUILD, topic="ai", actor_id=None, older_than=None, limit=9) == []
        assert await table.people(GUILD) == [8]
    finally:
        await _clear()
        await db.close()


async def test_a_setting_can_be_nobodys_choice_again():
    from utils.db import settings_audit

    await db.init()
    try:
        await _clear()
        given = {"guild_id": GUILD, "subsystem": "automod", "name": "caps_action", "settings_key": "automod_caps_action", "actor_id": 8}
        await settings_audit.set_value_with_audit(
            **given, prev_value_raw=None, new_value_raw="staff", actor_type="user",
            mutation_id="7b0c3f4e-0000-4000-8000-000000000001",
        )
        await settings_audit.clear_value_with_audit(
            **given, prev_value_raw="staff", mutation_id="7b0c3f4e-0000-4000-8000-000000000002",
        )
        rows = await pool.get().fetch("SELECT 1 FROM guild_settings WHERE guild_id = $1", GUILD)
        assert rows == []
        assert await settings_audit.count_for_guild(GUILD) == 2
    finally:
        await _clear()
        await db.close()


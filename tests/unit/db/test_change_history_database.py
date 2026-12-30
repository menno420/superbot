"""The history on a real database: what was there before, a page, and an undo."""

import asyncio
import os
from pathlib import Path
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
    for name in (
        "change_history", "command_routing_policy", "settings_mutation_audit",
        "filter_place_values", "wordfilter_config", "prohibited_words",
    ):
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


async def _run_migration(name):
    file = Path(__file__).parents[3] / "disbot" / "migrations" / name
    async with pool.get().acquire() as conn, conn.transaction():
        await conn.execute(file.read_text(encoding="utf-8"))


async def test_what_was_there_before_can_be_read():
    """The copy of 139: text, a number, nothing and an id. The page failed on these."""
    guild = SimpleNamespace(
        id=GUILD, me=None, get_channel=lambda _i: None,
        get_member=lambda _i: None, get_role=lambda _i: None,
    )
    audit = """INSERT INTO settings_mutation_audit
        (mutation_id, guild_id, subsystem, name, settings_key, prev_value_raw,
         new_value_raw, actor_id, actor_type, mutation_type)
        VALUES (gen_random_uuid(), $1, 'automod', $2, 'k', $3, $4, 8, 'user', 'set_value')"""
    await db.init()
    try:
        await _clear()
        await pool.execute("DELETE FROM change_history")  # 139 only fills an empty table
        for name, was, now in (
            ("caps_action", None, "staff"), ("caps_percent", "70", "80"),
            ("caps_percent", "80", "80"), ("caps_text", "Hush", ""),
        ):
            await pool.execute(audit, (GUILD, name, was, now))
        await pool.execute(
            """INSERT INTO binding_audit_log (mutation_id, guild_id, subsystem,
               binding_name, actor_id, action, old_target_id, new_target_id)
               VALUES (gen_random_uuid(), $1, 'logging', 'mod_channel', 8, 'set', NULL, $2)""",
            (GUILD, CHANNEL),
        )
        await _run_migration("139_change_history.sql")
        rows = await table.page(GUILD, topic=None, actor_id=None, older_than=None, limit=9)
        assert {(r["target"], r["before"], r["after"], r["topic"]) for r in rows} == {
            ("setting:automod.caps_action", None, "staff", "filters"),
            ("setting:automod.caps_percent", "70", "80", "filters"),
            ("setting:automod.caps_text", "Hush", "", "filters"),
            ("binding:logging.mod_channel", None, str(CHANNEL), "settings"),
        }
        assert len((await change_history.entries(guild))["entries"]) == 4
    finally:
        await _clear()
        await pool.execute("DELETE FROM binding_audit_log WHERE guild_id = $1", (GUILD,))
        await db.close()


async def test_values_with_an_extra_layer_are_made_plain_once():
    await db.init()
    try:
        await _clear()
        given = {
            "guild_id": GUILD, "actor_id": 8, "topic": "filters", "subsystem": "automod",
            "undo_of": None, "source": "website", "kind": "set_value",
        }
        # As the first version wrote them: already JSON, in a text.
        await table.add(**given, target="a", before='"warn"', after="null")
        await table.add(**given, target="b", before='{"x": null}', after='{"x": 7}')
        await _run_migration("140_change_history_values.sql")
        await table.add(**given, target="c", before=None, after="80")
        rows = await table.page(GUILD, topic=None, actor_id=None, older_than=None, limit=9)
        assert [(r["before"], r["after"]) for r in rows] == [
            (None, "80"), ({"x": None}, {"x": 7}), ("warn", None),
        ]
    finally:
        await _clear()
        await db.close()


async def test_who_changed_it_since_is_about_the_same_choice():
    await db.init()
    try:
        await _clear()
        at = f"channel:{CHANNEL}"
        for actor, kind, key in (
            (1, "set_place_filters", "filter:caps"),
            (2, "set_place_filters", "filter:caps"),
            (3, "set_place_filters", "filter:spam"),
            (4, "set_place_features", "games"),
        ):
            await table.add(
                guild_id=GUILD, actor_id=actor, source="discord", topic="filters",
                subsystem="cog_routing", kind=kind, target=at,
                before={key: None}, after={key: False}, undo_of=None,
            )
        rows = await table.page(GUILD, topic=None, actor_id=1, older_than=None, limit=9)
        first = rows[0]["id"]
        kinds = ["set_place_filters"]
        found = await table.last_for(GUILD, at, first, kinds=kinds, keys=["filter:caps"])
        assert found["actor_id"] == 2
        found = await table.last_for(GUILD, at, first, kinds=kinds, keys=None)
        assert found["actor_id"] == 3
        assert await table.last_for(GUILD, at, first, kinds=["set_ai_place"], keys=None) is None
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


@pytest.mark.parametrize("old", ["70", "070", None])
async def test_intervening_save_is_never_overwritten(monkeypatch, old):
    """Stop after History's read. Another admin commits before the writer starts."""
    from core.events import bus
    from cogs.automod.schemas import AUTOMOD_CONFIG_SCHEMA
    from core.runtime import subsystem_schema
    from services.settings_mutation import SettingsMutationPipeline
    from utils.db import settings_audit

    monkeypatch.setattr(bus, "emit", AsyncMock())
    monkeypatch.setitem(subsystem_schema._REGISTRY, "automod", AUTOMOD_CONFIG_SCHEMA)
    monkeypatch.setattr(SettingsMutationPipeline, "_validate_authority", AsyncMock())
    guild = SimpleNamespace(id=GUILD, me=None, get_member=lambda _: None)
    member = SimpleNamespace(id=8)
    writer = SettingsMutationPipeline()
    read = change_history._now

    async def competing_save(*args, **kwargs):
        reviewed = await read(*args, **kwargs)
        await writer.set_value(guild, "automod", "caps_percent", 90, SimpleNamespace(id=9))
        return reviewed

    async def clear():
        await _clear()
        await pool.execute("DELETE FROM guild_settings WHERE guild_id = $1", (GUILD,))

    await db.init()
    try:
        await clear()
        saved = await writer.set_value(guild, "automod", "caps_percent", 80, member)
        key = saved.settings_key
        writer._invalidate_cache(GUILD, key)
        # A migration-139 row can have no source. Recreate both restore and clear.
        await pool.execute(
            "UPDATE change_history SET before = COALESCE($2::jsonb, 'null'::jsonb), "
            "source = NULL WHERE guild_id = $1", (GUILD, old),
        )
        (entry,) = (await change_history.entries(guild))["entries"]
        change = int(entry["id"])
        assert await table.get(GUILD + 1, change) is None
        monkeypatch.setattr(change_history, "_now", competing_save)
        with pytest.raises(change_history.ChangedSinceError) as conflict:
            await change_history.undo(guild, member, change)
        assert await db.get_setting(GUILD, key) == "90"
        assert await settings_audit.count_for_guild(GUILD) == 2
        assert len((await change_history.entries(guild))["entries"]) == 2
        monkeypatch.setattr(change_history, "_now", read)
        # Losing permission at execution and failing the History insert both
        # roll back the owner write and its audit. Neither consumes confirmation.
        rights = iter([True, True, False])
        with pytest.raises(change_history.UndoError, match="permission"):
            await change_history.undo(
                guild, member, change, seen=conflict.value.seen, authorize=lambda: next(rights)
            )
        with monkeypatch.context() as failed:
            failed.setattr(table, "add", AsyncMock(side_effect=OSError("history insert")))
            with pytest.raises(OSError, match="history insert"):
                await change_history.undo(guild, member, change, seen=conflict.value.seen)
        assert await db.get_setting(GUILD, key) == "90"
        assert await settings_audit.count_for_guild(GUILD) == 2
        await change_history.undo(guild, member, change, seen=conflict.value.seen)
        assert await db.get_setting(GUILD, key) == ("70" if old else "")
        with pytest.raises(change_history.UndoError):
            await change_history.undo(guild, member, change, seen=conflict.value.seen)
        rows = await table.page(GUILD, topic=None, actor_id=None, older_than=None, limit=9)
        assert len(rows) == 3 and rows[0]["undo_of"] == change
        assert rows[0]["before"] == "90" and rows[0]["after"] == ("70" if old else None)
        assert rows[0]["actor_id"] == 8 and rows[1]["actor_id"] == 9
        assert await settings_audit.count_for_guild(GUILD) == 3
    finally:
        await clear()
        await db.close()


async def test_two_undo_clicks_and_multi_value_conflict(monkeypatch):
    from core.events import bus
    from services import filter_places

    monkeypatch.setattr(bus, "emit", AsyncMock())
    channel = SimpleNamespace(id=CHANNEL, name="games", type="text", category_id=None)
    guild = SimpleNamespace(id=GUILD, me=None, get_channel={CHANNEL: channel}.get, get_member=lambda _: None)
    member = SimpleNamespace(id=8)
    place = dict(guild_id=GUILD, scope_type="channel", scope_id=CHANNEL)
    both = asyncio.Event()
    reads = 0
    read = change_history._now

    async def overlap(*args):
        nonlocal reads
        value = await read(*args)
        reads += 1
        if reads == 2:
            both.set()
        await asyncio.wait_for(both.wait(), 5)
        return value

    await db.init()
    try:
        await _clear()
        await command_routing.set_policy(**place, cog_name="fishing", enabled=False, actor_id=8)
        (first,) = (await change_history.entries(guild))["entries"]
        with monkeypatch.context() as paused:
            paused.setattr(change_history, "_now", overlap)
            results = await asyncio.gather(
                *(change_history.undo(guild, member, int(first["id"]), authorize=lambda: True)
                  for _ in range(2)), return_exceptions=True,
            )
        assert sum(isinstance(r, tuple) for r in results) == 1, results
        assert sum(isinstance(r, change_history.UndoError) for r in results) == 1, results
        second, original = (await change_history.entries(guild))["entries"]
        assert second["is_undo"] and original["undone"]
        await filter_places.write(**place, values={"caps_percent": 70, "caps_action": "staff"}, actor_id=8)
        entry = (await change_history.entries(guild))["entries"][0]

        async def change_one(*args):
            reviewed = await read(*args)
            await filter_places.write(**place, values={"caps_percent": 90}, actor_id=9)
            return reviewed

        with monkeypatch.context() as paused:
            paused.setattr(change_history, "_now", change_one)
            with pytest.raises(change_history.ChangedSinceError):
                await change_history.undo(guild, member, int(entry["id"]))
        assert (await filter_places.values_of(GUILD))[("channel", CHANNEL)] == {
            "caps_percent": 90, "caps_action": "staff",
        }
    finally:
        await _clear()
        await db.close()


async def test_word_restores_and_audit_delivery_warning(monkeypatch):
    from core.events import bus
    from services import prohibited_words_service as words

    monkeypatch.setattr(bus, "emit", AsyncMock(side_effect=RuntimeError("offline")))
    guild = SimpleNamespace(id=GUILD, me=None, get_member=lambda _: None)
    await db.init()
    try:
        await _clear()
        await words.add_prohibited_word(GUILD, "example", actor_id=8)
        await words.set_wordfilter_strict(GUILD, True, actor_id=8)
        for entry in (await change_history.entries(guild))["entries"]:
            _, warning = await change_history.undo(guild, SimpleNamespace(id=9), int(entry["id"]))
            assert "Saved" in warning and "notification failed" in warning
        assert not await db.get_wordfilter_strict(GUILD)
        assert not await db.get_prohibited_words(GUILD)
        assert len((await change_history.entries(guild))["entries"]) == 4
    finally:
        await _clear()
        await db.close()


@pytest.mark.parametrize("manual_target", [None, CHANNEL])
async def test_auto_adoption_cannot_replace_a_late_choice(monkeypatch, manual_target):
    """The listener has read no row when the owner commits a set or clear."""
    from cogs.economy.schemas import ECONOMY_CONFIG_SCHEMA
    from core.resources.status import ResourceStatus
    from core.runtime.bindings import get_binding
    from core.runtime.subsystem_schema import BindingKind
    from services import binding_mutation as mutation

    guild = SimpleNamespace(id=GUILD, me=SimpleNamespace(id=1))
    owner = SimpleNamespace(id=8)
    pipeline = mutation.BindingMutationPipeline()
    slot = (guild, "economy", "log_channel", BindingKind.CHANNEL)
    monkeypatch.setattr(mutation, "get_schema", lambda _: ECONOMY_CONFIG_SCHEMA)
    monkeypatch.setattr(pipeline, "_validate_authority", AsyncMock())
    monkeypatch.setattr(
        mutation, "validate_binding_target", AsyncMock(return_value=ResourceStatus.BOUND)
    )
    emit = AsyncMock()
    audit = AsyncMock()
    monkeypatch.setattr(pipeline, "_emit_event", emit)
    monkeypatch.setattr(mutation, "emit_audit_action", audit)

    async def clean():
        await _clear()
        await pool.execute("DELETE FROM binding_audit_log WHERE guild_id = $1", (GUILD,))
        await pool.execute("DELETE FROM subsystem_bindings WHERE guild_id = $1", (GUILD,))

    async def read_then_choose(*args):
        snapshot = await get_binding(*args)
        monkeypatch.setattr(mutation, "get_binding", get_binding)
        if manual_target is None:
            await pipeline.clear_binding(*slot, owner)
        else:
            await pipeline.set_binding(*slot, manual_target, owner)
        return snapshot

    await db.init()
    try:
        await clean()
        monkeypatch.setattr(mutation, "get_binding", read_then_choose)
        with pytest.raises(mutation.BindingAlreadyChosenError):
            await pipeline.set_binding(
                *slot, CHANNEL + 1, None, actor_type="system", only_if_absent=True
            )
        saved = await get_binding(GUILD, "economy", "log_channel")
        assert saved.target_id == manual_target
        assert saved.version == 1
        assert await mutation.bindings_db.get_audit_count(GUILD) == 1
        emit.assert_awaited_once()
        audit.assert_awaited_once()
    finally:
        await clean()
        await db.close()

"""The setup draft on a real database: remove one version of a row, not its successor."""

import os
from unittest.mock import patch

import pytest

from services import setup_draft
from services.setup_operations import SetupOperation
from utils import db

pytestmark = pytest.mark.skipif(
    not os.environ.get("REQUIRE_POSTGRES"),
    reason="REQUIRE_POSTGRES unset — real-Postgres test",
)

GUILD = 1398000000000990011


def _op(name, value):
    return SetupOperation("set_setting", "moderation", setting_name=name, value=value)


async def _stage(name, value):
    await setup_draft.append(_op(name, value), guild_id=GUILD, actor_id=7, label=name)


async def test_discard_removes_what_was_shown_and_keeps_a_newer_version():
    await db.init()
    try:
        await setup_draft.clear(GUILD)
        await _stage("dm_on_action", "true")
        await _stage("require_reason", "true")
        shown = await setup_draft.list_rows(GUILD)
        await _stage("require_reason", "false")  # edited after it was shown

        assert await setup_draft.discard(GUILD, shown) == 1
        left = await setup_draft.list_rows(GUILD)
        assert [(row.op.setting_name, row.op.value) for row in left] == [
            ("require_reason", "false")
        ]
        assert left[0].id == shown[1].id
        assert left[0].seq != shown[1].seq
        assert await setup_draft.discard(GUILD, []) == 0
    finally:
        await setup_draft.clear(GUILD)
        await db.close()


async def test_channel_preset_and_manual_picker_share_one_destination():
    from asyncio import gather

    await db.init()
    try:
        await setup_draft.clear(GUILD)
        planned = SetupOperation(
            "create_channel",
            "logging",
            binding_name="mod_channel",
            resource_name="mod-logs",
            resource_mode="create",
            target_kind="channel",
        )
        chosen = SetupOperation(
            "bind_channel",
            "logging",
            binding_name="mod_channel",
            target_id=1234,
            target_kind="channel",
        )

        async def preset():
            return await setup_draft.replace_recommended_for_section(
                GUILD, "logging_presets", [planned], actor_id=7, preset_slug="balanced"
            )

        async def pick():
            await setup_draft.append(chosen, guild_id=GUILD, actor_id=8, label="chosen")

        await preset()
        original = await setup_draft.list_rows(GUILD)
        assert original[0].staging_kind == "preset"
        assert original[0].op.metadata["source"] == "preset:balanced"
        with patch.object(
            setup_draft.db, "insert", side_effect=RuntimeError("fail after delete")
        ):
            with pytest.raises(RuntimeError, match="fail after delete"):
                await preset()
        assert await setup_draft.list_rows(GUILD) == original

        await pick()
        result = await preset()
        assert len(result.conflicts) == 1
        assert [row.op.target_id for row in await setup_draft.list_rows(GUILD)] == [
            1234
        ]
        await setup_draft.clear(GUILD)
        await gather(pick(), preset())
        assert [row.op.target_id for row in await setup_draft.list_rows(GUILD)] == [
            1234
        ]
    finally:
        await setup_draft.clear(GUILD)
        await db.close()


async def test_fill_empty_race_preserves_winner_without_extra_audit():
    from asyncio import gather
    from uuid import uuid4
    from utils.db import bindings

    guild = GUILD + 37

    async def write(target):
        return await bindings.upsert_with_audit(
            guild_id=guild,
            subsystem="logging",
            binding_name="mod_channel",
            kind="channel",
            target_id=target,
            status="bound",
            actor_id=7,
            actor_type="user",
            mutation_id=str(uuid4()),
            old_target_id=None,
            old_status=None,
            only_if_empty=True,
        )

    await db.init()
    try:
        assert await write(1)
        await bindings.clear_with_audit(
            guild_id=guild,
            subsystem="logging",
            binding_name="mod_channel",
            kind="channel",
            actor_id=7,
            actor_type="user",
            mutation_id=str(uuid4()),
            old_target_id=1,
            old_status="bound",
        )
        results = await gather(write(2), write(3))
        assert sorted(results) == [False, True]
        row = await bindings.get_one(guild, "logging", "mod_channel")
        assert row["target_id"] == 2 + results.index(True)
        assert await bindings.get_audit_count(guild) == 3
    finally:
        await bindings.delete_active_bindings_for_guild(guild)
        await bindings.purge_binding_audit_for_guild(guild)
        await db.close()

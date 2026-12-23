"""The settings move on a real Postgres.

The mocked tests passed while the first statement failed on every real
database ("completed_at is ambiguous"), so the move never worked live
(2026-12-23). Skipped without ``DATABASE_URL``.
"""

from __future__ import annotations

import os
from unittest.mock import MagicMock

import asyncpg
import discord
import pytest
import pytest_asyncio

from core.runtime import bindings
from services import binding_backfill
from utils.db import platform_migration_checkpoints as checkpoints

# ruff: noqa: S101

_GUILD = 9_215_000_000_000_000_113
_CHANNEL = 9_215_000_000_000_000_114


@pytest_asyncio.fixture
async def _db():
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL unset — real-Postgres integration test skipped (CI)")
    from cogs.economy.schemas import register_schemas as economy
    from cogs.xp.schemas import register_schemas as xp
    from utils.db import pool

    try:
        await pool.init()
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"Postgres unreachable ({type(exc).__name__}) — skipped")
    economy()
    xp()

    async def clean() -> None:
        for table in (
            "guild_settings",
            "subsystem_bindings",
            "binding_audit_log",
            "platform_migration_checkpoints",
        ):
            await pool.execute(f"DELETE FROM {table} WHERE guild_id=$1", (_GUILD,))  # noqa: S608

    await clean()
    try:
        yield pool
    finally:
        await clean()
        await pool.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("guild_id", [_GUILD, None])
async def test_a_checkpoint_keeps_its_end_time_until_a_new_end(_db, guild_id):
    name = "test_checkpoint_113"
    try:
        for status, done in (("in_progress", False), ("complete", True), ("pending", False)):
            await checkpoints.upsert_checkpoint(
                name=name, guild_id=guild_id, status=status, mark_completed=done
            )
        row = await checkpoints.get_checkpoint(name, guild_id)
        assert row["status"] == "pending"
        assert row["completed_at"] is not None
    finally:
        await _db.execute(
            "DELETE FROM platform_migration_checkpoints WHERE name=$1", (name,)
        )


@pytest.mark.asyncio
async def test_the_move_writes_the_setting_once(_db):
    from utils.db import settings

    channel = MagicMock(spec=discord.TextChannel)
    channel.id = _CHANNEL
    guild = MagicMock(spec=discord.Guild, id=_GUILD)
    guild.get_channel.side_effect = lambda cid: channel if cid == _CHANNEL else None
    await settings.set_setting(_GUILD, "economy_log_channel", str(_CHANNEL))

    first = await binding_backfill.apply_backfill(guild, actor_id=1)
    assert first.error is None
    assert first.write_status_counts["written"] == 1
    value = await bindings.get_binding(_GUILD, "economy", "log_channel")
    assert value.is_bound
    assert value.target_id == _CHANNEL
    assert (await checkpoints.get_checkpoint("binding_backfill", _GUILD))["status"] == (
        "complete"
    )

    again = await binding_backfill.apply_backfill(guild, actor_id=1)
    assert again.error is None
    assert "written" not in again.write_status_counts

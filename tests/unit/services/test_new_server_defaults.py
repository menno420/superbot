"""The starter set for a new server, and what stays as it was (Q-0278)."""

from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import asyncpg
import pytest
import pytest_asyncio

from services import new_server_defaults
from services.counter_config import load_policy as load_counters
from services.giveaway_config import load_policy as load_giveaways
from services.server_logging_config import load_policy as load_logging
from services.welcome_config import load_policy as load_welcome

# ruff: noqa: S101, S608

_NEW = 9_215_000_000_000_000_201
_OLD = 9_215_000_000_000_000_202


def test_private_and_noisy_logs_are_not_in_the_starter_set() -> None:
    names = {name for _subsystem, name in new_server_defaults.STARTER_SETTINGS}
    assert "messages_enabled" not in names
    assert "voice_enabled" not in names


@pytest.mark.parametrize(("known", "calls"), [(True, 0), (False, 1)])
async def test_only_a_server_we_never_met_gets_the_set(known: bool, calls: int) -> None:
    from cogs.setup_cog import SetupCog

    cog = SetupCog(MagicMock())
    guild = MagicMock(id=7, owner_id=8)
    session = SimpleNamespace(setup_channel_id=1, setup_message_id=2) if known else None
    with (
        patch("cogs.setup_cog.post_launcher", AsyncMock(return_value=(None, None))),
        patch(
            "cogs.setup_cog.setup_session.resume_session",
            AsyncMock(return_value=session),
        ),
        patch("cogs.setup_cog.setup_session.start_session", AsyncMock()) as start,
        patch("cogs.setup_cog.new_server_defaults.apply", AsyncMock()) as apply,
    ):
        await cog._handle_join(guild)
    assert apply.await_count == calls
    start.assert_awaited_once()


@pytest_asyncio.fixture
async def _db():
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL unset — real-Postgres integration test skipped (CI)")
    from cogs.counters.schemas import register_schemas as counters
    from cogs.logging.schemas import register_schemas as logs
    from cogs.proof_channel.schemas import register_schemas as proof
    from cogs.welcome.schemas import register_schemas as welcome
    from utils.db import pool

    try:
        await pool.init()
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"Postgres unreachable ({type(exc).__name__}) — skipped")
    for register in (counters, logs, proof, welcome):
        register()

    async def clean() -> None:
        for guild_id in (_NEW, _OLD):
            await pool.execute("DELETE FROM guild_settings WHERE guild_id=$1", (guild_id,))

    await clean()
    try:
        yield pool
    finally:
        await clean()
        await pool.close()


async def test_a_new_server_starts_with_logs_and_goodbye(_db) -> None:
    written = await new_server_defaults.apply(SimpleNamespace(id=_NEW))
    assert written == len(new_server_defaults.STARTER_SETTINGS)
    logs = await load_logging(_NEW)
    assert logs.enabled
    assert logs.members_enabled and logs.roles_enabled and logs.moderation_enabled
    assert logs.channels_enabled and logs.server_enabled
    assert not logs.messages_enabled
    assert not logs.voice_enabled
    assert (await load_welcome(_NEW)).leave_enabled
    # A second run finds stored values and writes nothing.
    assert await new_server_defaults.apply(SimpleNamespace(id=_NEW)) == 0


async def test_a_running_server_gets_the_quiet_three_only(_db) -> None:
    welcome = await load_welcome(_OLD)
    assert welcome.enabled
    assert not welcome.leave_enabled
    assert not welcome.any_action_enabled
    assert (await load_giveaways(_OLD)).enabled
    counters = await load_counters(_OLD)
    assert counters.enabled
    assert not counters.any_bound
    assert not (await load_logging(_OLD)).enabled


async def test_an_explicit_off_stays_off(_db) -> None:
    from utils.db import settings

    for key in ("welcome_enabled", "giveaways_enabled", "counters_enabled"):
        await settings.set_setting(_OLD, key, "false")
    await settings.set_setting(_OLD, "logging_enabled", "false")
    assert not (await load_welcome(_OLD)).enabled
    assert not (await load_giveaways(_OLD)).enabled
    assert not (await load_counters(_OLD)).enabled
    await new_server_defaults.apply(SimpleNamespace(id=_OLD))
    assert not (await load_logging(_OLD)).enabled

"""Regression: cog-routing lookups with real Discord snowflakes.

Production logs (2026-12-21) showed every channel-scope routing lookup failing
with ``invalid input for query argument $3: 1403818013408624642 (value out of
int32 range)``: ``COALESCE($3, -1)`` let PostgreSQL infer ``$3`` from the
``-1`` literal as ``integer``. ``access_projection`` swallowed the error into
"unknown", so a per-channel cog toggle was never read.

The setup preflight had a second, independent break: it called the
keyword-only ``is_cog_enabled`` positionally, a guaranteed ``TypeError`` that
the fail-safe ``except`` hid. A plain ``AsyncMock`` accepts any call shape,
which is how the old test passed; these tests patch with ``autospec``.
"""

from __future__ import annotations

import inspect
import os
from types import SimpleNamespace
from unittest.mock import patch

import asyncpg
import pytest
import pytest_asyncio

from services import command_routing
from services.setup_operations import SetupOperation, preflight_operations
from utils.db import command_routing as routing_db
from utils.db import pool

_SNOWFLAKE = 1403818013408624642  # the channel id from the production log
_GUILD = 9_100_000_000_000_000_001


def test_get_one_casts_scope_id_to_bigint() -> None:
    """The lookup must cast ``$3``; an uncast ``COALESCE($3, -1)`` is int4."""
    src = inspect.getsource(routing_db.get_one)
    assert "COALESCE($3::bigint, -1)" in src
    assert "COALESCE($3, -1)" not in src.replace("``COALESCE($3, -1)``", "")


@pytest.mark.asyncio
async def test_preflight_cog_routing_calls_resolver_with_its_real_signature():
    op = SetupOperation(
        kind="set_cog_routing",
        subsystem="economy",
        target_id=_SNOWFLAKE,
        value=False,
    )
    with patch(
        "services.command_routing.is_cog_enabled",
        autospec=True,
        return_value=True,
    ) as resolver:
        entries = await preflight_operations([op], guild=SimpleNamespace(id=100))
    resolver.assert_awaited_once_with(
        guild_id=100,
        cog_name="economy",
        channel_id=_SNOWFLAKE,
        category_id=None,
    )
    assert entries[0].would_change is True
    assert entries[0].preflight_skipped_reason in (None, "")


@pytest_asyncio.fixture
async def routing_db_live():
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL unset — real-Postgres integration test skipped (CI)")
    try:
        await pool.init()
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"Postgres unreachable ({type(exc).__name__}) — skipped")
    sweep = "DELETE FROM command_routing_policy WHERE guild_id = $1"
    await pool.execute(sweep, (_GUILD,))
    try:
        yield
    finally:
        await pool.execute(sweep, (_GUILD,))
        await pool.close()


@pytest.mark.asyncio
async def test_channel_policy_with_snowflake_id_is_read_back(routing_db_live):
    await routing_db.set_one(_GUILD, "channel", _SNOWFLAKE, "games", False, 1)
    await routing_db.set_one(_GUILD, "guild", None, "games", True, 1)

    row = await routing_db.get_one(_GUILD, "channel", _SNOWFLAKE, "games")
    assert row is not None and row["enabled"] is False
    assert (
        await command_routing.is_cog_enabled(
            guild_id=_GUILD,
            cog_name="games",
            channel_id=_SNOWFLAKE,
            category_id=_SNOWFLAKE + 1,
        )
        is False
    )
    # Another channel falls through the (missing) category to the guild row.
    assert (
        await command_routing.is_cog_enabled(
            guild_id=_GUILD,
            cog_name="games",
            channel_id=_SNOWFLAKE + 2,
            category_id=_SNOWFLAKE + 3,
        )
        is True
    )

"""Quota arithmetic, admission ordering, and optional real PostgreSQL race tests."""

import asyncio
import os
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import asyncpg
import pytest
import pytest_asyncio

from core.runtime.ai.image_contracts import ImageProfile, ImageRequest
from utils.db import ai_image_usage as usage


def request(number=1, user=10, profile=ImageProfile.QUICK):
    return ImageRequest(number, 100, user, profile, "no prompt is stored")


async def reserve(req):
    return await usage.reserve(
        request_id=req.request_id, guild_id=req.guild_id, user_id=req.user_id,
        profile=req.profile.value, cost=req.profile.reserved_tenths,
    )


@pytest.fixture
def conn(monkeypatch):
    connection = MagicMock()
    connection.execute = AsyncMock()
    connection.fetchval = AsyncMock(side_effect=[False, False])
    connection.fetchrow = AsyncMock(return_value={"jobs": 0, "units": 0, "member_jobs": 0})
    db_pool = MagicMock()
    db_pool.acquire.return_value.__aenter__.return_value = connection
    monkeypatch.setattr(usage.pool, "get", lambda: db_pool)
    return connection


@pytest.mark.parametrize("totals,profile,status", [
    ({"jobs": 10, "units": 0, "member_jobs": 0}, ImageProfile.QUICK, "daily_limit"),
    ({"jobs": 9, "units": 9470, "member_jobs": 0}, ImageProfile.QUICK, "daily_limit"),
    ({"jobs": 9, "units": 9000, "member_jobs": 0}, ImageProfile.QUALITY, "daily_limit"),
    ({"jobs": 2, "units": 1152, "member_jobs": 2}, ImageProfile.QUALITY, "member_limit"),
    ({"jobs": 9, "units": 8958, "member_jobs": 1}, ImageProfile.QUALITY, "reserved"),
])
async def test_quota_arithmetic(conn, totals, profile, status):
    conn.fetchrow.return_value = totals
    assert await reserve(request(profile=profile)) == status
    assert "pg_advisory_xact_lock" in conn.execute.await_args_list[0].args[0]
    assert conn.execute.await_count == (2 if status == "reserved" else 1)
    if status == "reserved":
        args = conn.execute.await_args_list[1].args
        assert args[1:] == (1, 100, 10, "quality", 1042)


@pytest.mark.parametrize("checks,status", [
    ([True], "duplicate"), ([False, True], "busy"),
])
async def test_duplicate_and_pending_lease_before_quota(conn, checks, status):
    conn.fetchval.side_effect = checks
    assert await reserve(request()) == status
    conn.fetchrow.assert_not_awaited()
    assert conn.execute.await_count == 1


@pytest_asyncio.fixture
async def isolated_postgres(monkeypatch):
    """Explicit test DSN only, never use SuperBot's production DATABASE_URL."""
    dsn = os.getenv("AI_IMAGE_TEST_DB_DSN")
    if not dsn:
        pytest.skip("AI_IMAGE_TEST_DB_DSN not supplied (isolated PostgreSQL required)")
    schema = f"image_test_{uuid.uuid4().hex}"
    admin = await asyncpg.connect(dsn)
    test_pool = None
    try:
        await admin.execute(f'CREATE SCHEMA "{schema}"')
        test_pool = await asyncpg.create_pool(
            dsn, min_size=1, max_size=5, server_settings={"search_path": schema},
        )
        migrations = Path(__file__).resolve().parents[3] / "disbot" / "migrations"
        migration, = migrations.glob("*_ai_image_usage.sql")
        await test_pool.execute(migration.read_text(encoding="utf-8"))
        monkeypatch.setattr(usage.pool, "get", lambda: test_pool)
        yield test_pool
    finally:
        if test_pool is not None:
            await test_pool.close()
        await admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.close()


async def test_postgres_concurrent_reservations_and_restart(isolated_postgres):
    first, second = request(1), request(2, 20, ImageProfile.QUALITY)
    statuses = await asyncio.gather(reserve(first), reserve(second))
    assert sorted(statuses) == ["busy", "reserved"]
    winner = first if statuses[0] == "reserved" else second
    assert await reserve(winner) == "duplicate"
    await usage.settle(winner.request_id, "unavailable")
    assert await reserve(request(3, winner.user_id, ImageProfile.QUALITY)) == "reserved"
    await usage.settle(3, "success")
    assert await reserve(request(4, winner.user_id)) == "member_limit"
    row = await isolated_postgres.fetchrow(
        "SELECT COUNT(*) AS jobs, SUM(reserved_tenths) AS units FROM ai_image_usage",
    )
    assert row["jobs"] == 2
    assert row["units"] == winner.profile.reserved_tenths + 1042


async def test_postgres_shared_global_budget_and_expired_lease(isolated_postgres):
    for i in range(9):
        assert await reserve(request(i + 1, i + 100, ImageProfile.QUALITY)) == "reserved"
        await usage.settle(i + 1, "success")
    assert await reserve(request(10, 200, ImageProfile.QUALITY)) == "daily_limit"
    assert await reserve(request(11, 200)) == "reserved"
    # Simulate a process crash; expiration releases the lease but never refunds.
    await isolated_postgres.execute(
        "UPDATE ai_image_usage SET created_at=NOW()-INTERVAL '121 seconds' WHERE request_id=11",
    )
    assert await reserve(request(12, 201)) == "daily_limit"

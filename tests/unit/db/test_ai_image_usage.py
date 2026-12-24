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


async def reserve(req, source="manual"):
    return await usage.reserve(
        request_key=f"{source}:{req.request_id}", guild_id=req.guild_id,
        user_id=req.user_id if source=="manual" else None, source=source,
        profile=req.profile.value, cost=req.profile.reserved_tenths,
    )


@pytest.fixture
def conn(monkeypatch):
    connection = MagicMock()
    connection.execute = AsyncMock()
    connection.fetchval = AsyncMock(side_effect=[False, 0])
    connection.fetchrow = AsyncMock(return_value={"units": 0, "source_units": 0, "member_jobs": 0})
    db_pool = MagicMock()
    db_pool.acquire.return_value.__aenter__.return_value = connection
    monkeypatch.setattr(usage.pool, "get", lambda: db_pool)
    return connection


@pytest.mark.parametrize("totals,profile,source,status", [
    ({"units": 89900, "source_units": 0, "member_jobs": 0}, ImageProfile.QUICK, "manual", "daily_limit"),
    ({"units": 59500, "source_units": 59500, "member_jobs": 0}, ImageProfile.QUICK, "manual", "source_limit"),
    ({"units": 89500, "source_units": 29500, "member_jobs": 0}, ImageProfile.QUALITY, "adventure", "daily_limit"),
    ({"units": 30000, "source_units": 30000, "member_jobs": 0}, ImageProfile.QUALITY, "adventure", "source_limit"),
    ({"units": 11520, "source_units": 11520, "member_jobs": 10}, ImageProfile.QUALITY, "manual", "member_limit"),
    ({"units": 58958, "source_units": 58958, "member_jobs": 9}, ImageProfile.QUALITY, "manual", "reserved"),
    ({"units": 88958, "source_units": 28958, "member_jobs": 0}, ImageProfile.QUALITY, "adventure", "reserved"),
])
async def test_quota_arithmetic(conn, totals, profile, source, status):
    conn.fetchrow.return_value = totals
    assert await reserve(request(profile=profile), source) == status
    assert "pg_advisory_xact_lock" in conn.execute.await_args_list[0].args[0]
    assert conn.execute.await_count == (2 if status == "reserved" else 1)
    if status == "reserved":
        args = conn.execute.await_args_list[1].args
        assert args[1:] == (f"{source}:1", 100, 10 if source=="manual" else None, source, "quality", 1042)


@pytest.mark.parametrize("checks,status", [
    ([True], "duplicate"), ([False, 2], "busy"),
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
    requests = [request(1), request(2,20,ImageProfile.QUALITY), request(3,30)]
    statuses = await asyncio.gather(*(reserve(req) for req in requests))
    assert sorted(statuses) == ["busy", "reserved", "reserved"]
    winners = [req for req,status in zip(requests,statuses) if status=="reserved"]
    for winner in winners:
        assert await reserve(winner) == "duplicate"
        await usage.settle(f"manual:{winner.request_id}", "unavailable")
    for i in range(10):
        assert await reserve(request(10+i, 99)) == "reserved"
        await usage.settle(f"manual:{10+i}", "success")
    assert await reserve(request(30, 99)) == "member_limit"
    row = await isolated_postgres.fetchrow(
        "SELECT COUNT(*) AS jobs, SUM(reserved_tenths) AS units FROM ai_image_usage",
    )
    assert row["jobs"] == 12
    assert row["units"] == sum(w.profile.reserved_tenths for w in winners) + 5760


async def test_postgres_shared_global_budget_and_expired_lease(isolated_postgres):
    for i in range(57):
        assert await reserve(request(i + 1, i + 100, ImageProfile.QUALITY)) == "reserved"
        await usage.settle(f"manual:{i+1}", "success")
    assert await reserve(request(58, 200, ImageProfile.QUALITY)) == "source_limit"
    for i in range(28):
        assert await reserve(request(i+1, 200, ImageProfile.QUALITY), "adventure") == "reserved"
        await usage.settle(f"adventure:{i+1}", "success")
    assert await reserve(request(29, 200, ImageProfile.QUALITY), "adventure") == "source_limit"
    assert await reserve(request(59, 200)) == "reserved"
    # Simulate a process crash; expiration releases the lease but never refunds.
    await isolated_postgres.execute(
        "UPDATE ai_image_usage SET created_at=NOW()-INTERVAL '121 seconds' WHERE request_key='manual:59'",
    )
    assert await reserve(request(60, 201)) == "source_limit"
    assert await reserve(request(30, 201), "adventure") == "reserved"

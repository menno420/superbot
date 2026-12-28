"""Quota arithmetic, admission ordering, and optional real PostgreSQL race tests."""

import asyncio
import os
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import asyncpg
import pytest
import pytest_asyncio

from core.runtime.ai import image_budget
from core.runtime.ai.image_contracts import ImageProfile, ImageRequest
from utils.db import ai_image_usage as usage


def request(number=1, user=10, profile=ImageProfile.QUICK, guild=100):
    return ImageRequest(number, guild, user, profile, "no prompt is stored")


async def reserve(req, source="manual"):
    return await usage.reserve(
        request_key=f"{source}:{req.request_id}", guild_id=req.guild_id,
        user_id=req.user_id if source=="manual" else None, source=source,
        profile=req.profile.value, cost=req.profile.reserved_tenths,
        limits=image_budget.current().limits(source),
    )


def used(**some):
    return {"month_units": 0, "units": 0, "source_units": 0, "server_units": 0, "member_jobs": 0, **some}


@pytest.fixture
def conn(monkeypatch):
    connection = MagicMock()
    connection.execute = AsyncMock()
    connection.fetchval = AsyncMock(side_effect=[False, 0])
    connection.fetchrow = AsyncMock(return_value=used())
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
    ({"month_units": 2_789_000}, ImageProfile.QUALITY, "manual", "monthly_limit"),
    ({"month_units": 2_788_958}, ImageProfile.QUALITY, "manual", "reserved"),
    ({"server_units": 29_000}, ImageProfile.QUALITY, "manual", "server_limit"),
    ({"server_units": 28_958}, ImageProfile.QUALITY, "manual", "reserved"),
    ({"server_units": 14_000}, ImageProfile.QUALITY, "adventure", "server_limit"),
    ({"server_units": 30_000, "member_jobs": 10}, ImageProfile.QUICK, "manual", "member_limit"),
])
async def test_quota_arithmetic(conn, totals, profile, source, status):
    conn.fetchrow.return_value = used(**totals)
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
        assert await reserve(request(i + 1, i + 100, ImageProfile.QUALITY, guild=i % 3)) == "reserved"
        await usage.settle(f"manual:{i+1}", "success")
    assert await reserve(request(58, 200, ImageProfile.QUALITY)) == "source_limit"
    for i in range(28):
        assert await reserve(request(i+1, 200, ImageProfile.QUALITY, guild=i % 3), "adventure") == "reserved"
        await usage.settle(f"adventure:{i+1}", "success")
    assert await reserve(request(29, 200, ImageProfile.QUALITY), "adventure") == "source_limit"
    assert await reserve(request(59, 200)) == "reserved"
    # Simulate a process crash; expiration releases the lease but never refunds.
    await isolated_postgres.execute(
        "UPDATE ai_image_usage SET created_at=NOW()-INTERVAL '121 seconds' WHERE request_key='manual:59'",
    )
    assert await reserve(request(60, 201)) == "source_limit"
    assert await reserve(request(30, 201), "adventure") == "reserved"


async def test_postgres_one_server_leaves_room_for_the_others(isolated_postgres):
    for i in range(28):
        assert await reserve(request(i + 1, i + 100, ImageProfile.QUALITY)) == "reserved"
        await usage.settle(f"manual:{i+1}", "success")
    assert await reserve(request(50, 500, ImageProfile.QUALITY)) == "server_limit"
    # Its Adventure pictures have a share of their own, and another server can go on.
    assert await reserve(request(50, 500, ImageProfile.QUALITY), "adventure") == "reserved"
    assert await reserve(request(51, 500, ImageProfile.QUALITY, guild=101)) == "reserved"


async def test_postgres_month_counts_earlier_days_and_not_last_month(isolated_postgres, monkeypatch):
    async def earlier(key, day, tenths):
        await isolated_postgres.execute(
            f"""INSERT INTO ai_image_usage
                (request_key, guild_id, user_id, source, profile, reserved_tenths, status, usage_day)
                VALUES ($1, 1, 1, 'manual', 'quick', $2, 'success', {day})""",
            key, tenths,
        )

    first = "date_trunc('month', NOW() AT TIME ZONE 'UTC')::date"
    await earlier("old", f"{first} - 1", 500_000)
    assert (await usage.totals())["month"] == 0
    assert await reserve(request(1)) == "reserved"
    await usage.settle("manual:1", "success")
    used_now = await usage.totals()
    assert (used_now["today"], used_now["today_manual"], used_now["today_adventure"]) == (576, 576, 0)
    assert (used_now["today_images"], used_now["month"], used_now["month_images"]) == (1, 576, 1)
    monkeypatch.setenv("AI_IMAGE_MONTHLY_NEURONS", "100")
    assert await reserve(request(2)) == "monthly_limit"
    monkeypatch.delenv("AI_IMAGE_MONTHLY_NEURONS")
    today_is_first = await isolated_postgres.fetchval(
        f"SELECT (NOW() AT TIME ZONE 'UTC')::date = {first}",
    )
    if not today_is_first:
        await earlier("this-month", first, 2_789_000)
        assert (await usage.totals())["today"] == 576
        assert await reserve(request(3)) == "monthly_limit"


async def test_batch_counts_prior_member_usage(conn, monkeypatch):
    monkeypatch.setenv("AI_IMAGE_MEMBER_DAILY_IMAGES", "10")
    db = usage.pool.get()
    db.fetchrow = AsyncMock(return_value=used(member_jobs=5))
    args = dict(guild_id=100, user_id=10, cost=3456, jobs=6, limits=image_budget.current().limits("manual"))
    assert await usage.manual_batch_denial(**args) == "member_limit"
    db.fetchrow.return_value = used(member_jobs=4)
    assert await usage.manual_batch_denial(**args) is None
    conn.execute.assert_not_called()


async def test_missing_settlement_is_not_success(conn):
    usage.pool.get().execute = AsyncMock(return_value="UPDATE 0")
    with pytest.raises(RuntimeError, match="not settled"):
        await usage.settle("manual:1", "success")

"""Exercise the additive Q-0293 fixture on two disposable CI PostgreSQL servers.

No application DSN or production backup. Both databases start at template0.
Only synthetic data crosses between the services, via a custom-format archive.
"""

from __future__ import annotations

import asyncio
import os
import re
import subprocess
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest
from utils.db import migrations, pool, role_grants
from utils.db.codec import init_connection

DDL = Path(__file__).with_name("fixtures") / "grant_receipts.sql"
JOIN = datetime(2026, 12, 30, 12, 0, 0, 123456, tzinfo=timezone.utc)
TICK = timedelta(microseconds=1)
TABLES = {
    "grant_review_hold",
    "grant_approval_replay",
    "grant_enrollment_approval",
    "grant_member",
    "grant_earned_crossing",
    "grant_request",
    "grant_target",
    "grant_source",
    "grant_operation",
}


@asynccontextmanager
async def _empty_database(port):
    # Fixed CI loopback endpoints. Never use DATABASE_URL or an existing database.
    name = "grant_rehearsal_" + uuid4().hex
    options = {
        "host": "127.0.0.1",
        "port": port,
        "user": "superbot",
        "password": "superbot",
    }
    admin = await asyncpg.connect(database="superbot", **options)
    try:
        await admin.execute(f'CREATE DATABASE "{name}" TEMPLATE template0')
        try:
            async with asyncpg.create_pool(
                database=name, init=init_connection, min_size=1, max_size=2, **options
            ) as db:
                yield name, db
        finally:
            await admin.execute(f'DROP DATABASE "{name}"')
    finally:
        await admin.close()


def _restore(source, destination, original, copy):
    # Use the service's own matching client version. No shell, archive file or upload.
    archive = subprocess.run(
        ["docker", "exec", source, "pg_dump", "-U", "superbot", "-Fc", original],
        check=True,
        stdout=subprocess.PIPE,
        timeout=60,
    ).stdout
    subprocess.run(
        [
            "docker",
            "exec",
            "-i",
            destination,
            "pg_restore",
            "-U",
            "superbot",
            "--single-transaction",
            "--exit-on-error",
            "-d",
            copy,
        ],
        input=archive,
        check=True,
        timeout=60,
    )


async def _seed(db):
    past = JOIN - timedelta(days=7)
    await db.executemany(
        """INSERT INTO role_grants
           (guild_id, member_id, role_id, expires_at, granted_by, created_at)
           VALUES ($1,$2,$3,$4,$5,$6)""",
        [
            (11, 12, 13, JOIN - TICK, 14, past),  # overdue before new membership
            (11, 12, 15, JOIN + TICK, None, past),  # spans the join
            (11, 16, 17, JOIN, None, past),  # absent member and role
            (21, 12, 13, JOIN - TICK, 22, past),  # same IDs, other guild
        ],
    )
    # A real renewal consumes a sequence value without changing the existing ID
    # or original timestamp. Restoring to max(grant_id) would lose this detail.
    existing_id = await db.fetchval(
        "SELECT grant_id FROM role_grants WHERE guild_id=21"
    )
    await role_grants.grant(21, 12, 13, JOIN + timedelta(days=1), granted_by=23)
    renewed = await db.fetchrow("SELECT * FROM role_grants WHERE guild_id=21")
    assert renewed["grant_id"] == existing_id
    assert renewed["created_at"] == past
    assert renewed["expires_at"] == JOIN + timedelta(days=1)
    assert renewed["granted_by"] == 23


async def _timers(db):
    rows = await db.fetch("SELECT * FROM role_grants ORDER BY grant_id")
    sequence = await db.fetchrow(
        "SELECT last_value, is_called FROM role_grants_grant_id_seq"
    )
    return [dict(row) for row in rows], tuple(sequence)


async def _layout(db, tables):
    return await db.fetch(
        """SELECT t.relname, c.conname, pg_get_constraintdef(c.oid)
           FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid
           WHERE t.relnamespace = 'public'::regnamespace
             AND t.relname = ANY($1::text[])
           UNION ALL
           SELECT tablename, indexname, indexdef FROM pg_indexes
           WHERE schemaname = 'public' AND tablename = ANY($1::text[])
           ORDER BY 1, 2, 3""",
        sorted(tables),
    )


async def _check_unused(db, timers):
    assert await _timers(db) == timers
    assert (
        await migrations.applied_migration_versions()
        == migrations.migration_versions_on_disk()
    )
    assert TABLES <= await migrations.list_public_tables()
    for table in sorted(TABLES):
        assert await db.fetchval(f"SELECT count(*) FROM {table}") == 0
    assert await db.fetchval(
        """SELECT indisvalid AND indisunique AND indpred IS NOT NULL FROM pg_index
           WHERE indexrelid='one_pending_operation'::regclass"""
    )


@pytest.mark.parametrize("upgrade", [False, True], ids=["fresh", "from_080"])
async def test_grant_upgrade_and_restore(monkeypatch, upgrade):
    if os.environ.get("GRANT_REHEARSAL") != "1":
        pytest.skip("Requires the two disposable CI services")
    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("REQUIRE_POSTGRES") != "1"
    ):
        pytest.fail("Only run in the disposable PostgreSQL job")
    source = os.environ["GRANT_SOURCE_CONTAINER"]
    destination = os.environ["GRANT_RESTORE_CONTAINER"]
    if source == destination or not all(
        re.fullmatch("[0-9a-f]{64}", s) for s in (source, destination)
    ):
        pytest.fail("Expected two distinct CI service IDs")

    async with (
        _empty_database(5432) as (original, db),
        _empty_database(5433) as (copy, restored),
    ):
        monkeypatch.setattr(pool, "get", lambda: db)
        await migrations.ensure_migrations_table()
        await migrations.create_tables()
        if upgrade:
            ordered = migrations._ordered_migration_versions
            with monkeypatch.context() as patch:
                patch.setattr(
                    migrations,
                    "_ordered_migration_versions",
                    lambda names: [(v, f) for v, f in ordered(names) if v <= 80],
                )
                await migrations.run_migrations()
            assert max(await migrations.applied_migration_versions()) == 80
            await _seed(db)
            before = await _timers(db)
            assert len(before[0]) == 4
        await migrations.run_migrations()
        timers = await _timers(db)
        if upgrade:
            assert timers == before
        else:
            assert not timers[0]

        legacy = await _layout(db, {"role_grants"})
        assert legacy
        ddl = DDL.read_text(encoding="utf-8")
        async with db.acquire() as conn:
            with pytest.raises(asyncpg.DivisionByZeroError):
                async with conn.transaction():
                    await conn.execute(ddl)
                    await conn.execute("SELECT 1 / 0")
        assert TABLES.isdisjoint(await migrations.list_public_tables())
        assert await _timers(db) == timers

        await db.execute(ddl)
        await _check_unused(db, timers)
        assert await _layout(db, {"role_grants"}) == legacy
        layout = await _layout(db, TABLES | {"role_grants"})
        await asyncio.to_thread(_restore, source, destination, original, copy)
        monkeypatch.setattr(pool, "get", lambda: restored)
        await _check_unused(restored, timers)
        assert await _layout(restored, TABLES | {"role_grants"}) == layout
        # Reboot the legacy reader with unused additive tables still present.
        await migrations.ensure_migrations_table()
        await migrations.create_tables()
        await migrations.run_migrations()
        await _check_unused(restored, timers)
        await role_grants.grant(11, 12, 18, JOIN + TICK)
        rows, _ = await _timers(restored)
        last, called = timers[1]
        assert rows[:-1] == timers[0]
        assert rows[-1]["grant_id"] == last + int(called)

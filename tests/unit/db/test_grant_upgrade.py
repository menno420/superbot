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
        [
            "docker", "exec", source, "pg_dump", "-U", "superbot", "-Fc",
            # A snapshot can predate spending or cancellation. Never restore
            # bearer tickets, even if they appear fresh on the restored clock.
            "--exclude-table-data=public.grant_enrollment_approval", original,
        ],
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
    # Exercise the historical renewal before migration 144 exists.
    await db.execute(
        """INSERT INTO role_grants (guild_id, member_id, role_id, expires_at, granted_by)
           VALUES (21, 12, 13, $1, 23)
           ON CONFLICT (guild_id, member_id, role_id)
           DO UPDATE SET expires_at=EXCLUDED.expires_at, granted_by=EXCLUDED.granted_by""",
        JOIN + timedelta(days=1),
    )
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
            assert timers == ([dict(row, expiry_started_at=None) for row in before[0]], before[1])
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

        if upgrade:
            await _populated_restore(source, destination, original, db, layout)


async def _populated_restore(source, destination, original, db, layout):
    """Quarantined copy only. Do not start a writer from this snapshot."""
    from services.role_earned_grants import EarnedCrossing
    from services.role_earned_intake import capture
    from services.role_grant_ledger import GrantLedgerStore
    from services.role_grant_policy import Action, Evidence, Intent, Kind, Source, STAFF, Target
    from services.role_grants_service import Reservation
    from utils.db import role_grant_enrollment as enrollment
    from utils.db import role_grant_store as store

    first = (31, 12, JOIN.replace(year=2020))
    waiting = (31, 14, first[2])
    async with db.acquire() as conn, conn.transaction():
        now = await conn.fetchval("SELECT clock_timestamp()")
        decision = uuid4(), now
        issued = await enrollment.issue_approval(
            conn, first, 77, (13,), authorized=True, decision=(uuid4(), now)
        )
        pending = await enrollment.issue_approval(
            conn, waiting, 77, (13,), authorized=True, decision=decision
        )
        assert issued and pending

    async with db.acquire() as conn, conn.transaction():
        member = await enrollment.provision_enrollment(
            conn, first, first, 77, issued, authorized=True,
            manageable_ids=(13,), held_ids=frozenset(),
        )
        assert member
        role = Target(*first, 13)
        crossing = EarnedCrossing(uuid4(), role, member[3], 0, Kind.XP, 9, 5, 1, 0, 1, 2, 77)
        assert await capture(conn, crossing, correction=False, exempt=False)

    ledger = GrantLedgerStore(db)
    grant = Intent(role, member[3], 0, Action.GRANT, Source(Kind.STAFF, "42"))
    receipt = await ledger.reserve((Evidence(uuid4(), grant, 1, STAFF, 77),), (False,), JOIN)
    assert isinstance(receipt, Reservation) and await ledger.confirm(receipt)
    revoke = Intent(role, member[3], 1, Action.REVOKE, Source(Kind.STAFF, "43"))
    interrupted = await ledger.reserve((Evidence(uuid4(), revoke, 1, STAFF, 77),), (True,), JOIN)
    assert isinstance(interrupted, Reservation) and await ledger.pending(interrupted)
    async with db.acquire() as conn, conn.transaction():
        target = (*first, 13, member[3])
        event = uuid4()
        assert await store.hold_for_review(
            conn, target, event, reason="staff_revoke", actor_id=77,
            authorized=(77, target, event, "staff_revoke"),
        )
        assert await conn.fetchval("SELECT count(*) FROM grant_enrollment_approval") == 1

    async with _empty_database(5433) as (copy, restored):
        await asyncio.to_thread(_restore, source, destination, original, copy)
        assert await _layout(restored, TABLES | {"role_grants"}) == layout
        recovered = GrantLedgerStore(restored)
        assert not await recovered.pending(interrupted)
        assert not await recovered.confirm(interrupted)
        async with restored.acquire() as conn, conn.transaction():
            assert await conn.fetchval("SELECT event FROM grant_earned_crossing") == crossing.event
            assert await conn.fetchval("SELECT source_key FROM grant_source") == "42"
            assert await conn.fetchval("SELECT count(*) FROM grant_request") == 2
            assert await conn.fetchval(
                "SELECT count(*) FROM grant_operation WHERE jsonb_typeof(producer)='array'"
            ) == 2
            assert await conn.fetchval("SELECT count(*) FROM grant_operation WHERE status='pending'") == 1
            assert await enrollment.read_active(conn, *first[:2]) == member
            assert await store._needs_review(conn, first)
            assert await conn.fetchval("SELECT event FROM grant_review_hold") == event
            assert await conn.fetchval("SELECT count(*) FROM grant_approval_replay") == 2
            assert not await conn.fetchval("SELECT true FROM grant_enrollment_approval")
            assert await enrollment.provision_enrollment(
                conn, waiting, waiting, 77, pending, authorized=True,
                manageable_ids=(13,), held_ids=frozenset(),
            ) is None
            assert await enrollment.issue_approval(
                conn, waiting, 77, (13,), authorized=True, decision=decision
            ) is None
            # Verify restored constraints/triggers and exact-generation privacy.
            with pytest.raises(asyncpg.CheckViolationError):
                async with conn.transaction():
                    await conn.execute("UPDATE grant_review_hold SET actor_id=88")
            assert await enrollment.erase(conn, member)
            assert not await conn.fetchval("SELECT true FROM grant_review_hold")
        assert await db.fetchval("SELECT ticket FROM grant_enrollment_approval") == pending
        assert await db.fetchval("SELECT event FROM grant_review_hold") == event

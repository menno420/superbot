"""Exercise the actual production JSONB codec on an isolated test database."""

import os
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest

from services import setup_session as sessions
from utils.db import codec
from utils.db import setup_session as db


async def test_resume_after_reconnect_and_migration_replay(monkeypatch):
    dsn = os.getenv("USAGE_TEST_DB_DSN")
    if not dsn:
        pytest.skip("USAGE_TEST_DB_DSN requires isolated PostgreSQL")
    schema = "resume_" + uuid4().hex
    migrations = Path(__file__).resolve().parents[3] / "disbot" / "migrations"
    options = dict(
        min_size=1,
        max_size=2,
        init=codec.init_connection,
        server_settings={"search_path": schema},
    )
    admin = await asyncpg.connect(dsn)
    try:
        await admin.execute(f'CREATE SCHEMA "{schema}"')
        progress = sessions.EssentialProgress((1, 7), (1,), True)
        async with asyncpg.create_pool(dsn, **options) as pool:
            monkeypatch.setattr(db.pool, "get", lambda: pool)
            for path in sorted(migrations.glob("*_setup_session*.sql")):
                if path.name.startswith("132_"):
                    break
                await pool.execute(path.read_text(encoding="utf-8"))
            await db.upsert(guild_id=1, guild_name="test", owner_id=3)
            await pool.execute(
                "UPDATE setup_session SET essential_step=7, essential_message_id=8, current_step='review'"
            )
            migration = next(
                migrations.glob("*_setup_session_essential_progress.sql")
            ).read_text(encoding="utf-8")
            await pool.execute(migration)
            legacy = await sessions.resume_session(1)
            assert legacy.essential_step == 7 and legacy.essential_progress is None
            await sessions.set_essential_step(1, 7, progress)
            assert (await sessions.resume_session(1)).essential_message_id == 8
            await sessions.set_essential_anchor(1, None, 7, progress)
            await pool.execute(migration)
        async with asyncpg.create_pool(dsn, **options) as pool:
            monkeypatch.setattr(db.pool, "get", lambda: pool)
            saved = await sessions.resume_session(1)
            assert saved.essential_message_id is None and saved.essential_step == 7
            assert saved.essential_progress == progress
            await sessions.clear_essential_anchor(1)
            cleared = await sessions.resume_session(1)
            assert cleared.essential_progress is None and cleared.essential_step is None
            assert cleared.current_step == "review"
    finally:
        await admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.close()

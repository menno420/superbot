"""Exercise audit reads and restart cadence against a disposable PostgreSQL schema."""

import os
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest

from utils.db import btd6_sources, settings_audit


async def test_history_and_interrupted_chain(monkeypatch):
    dsn = os.environ.get("USAGE_TEST_DB_DSN")
    if not dsn:
        pytest.skip("needs isolated PostgreSQL")
    schema = "monitor_" + uuid4().hex
    migrations = Path(__file__).resolve().parents[3] / "disbot" / "migrations"
    conn = await asyncpg.connect(dsn)
    try:
        async with conn.transaction():
            await conn.execute(f'CREATE SCHEMA "{schema}"')
            await conn.execute(f'SET LOCAL search_path TO "{schema}"')
            monkeypatch.setattr(btd6_sources.pool, "get", lambda: conn)
            for name in (
                "029_settings_mutation_audit.sql",
                "048_btd6_ingestion_runs.sql",
            ):
                await conn.execute((migrations / name).read_text(encoding="utf-8"))
            await conn.execute("""INSERT INTO btd6_ingestion_runs
                  (source_key,status,triggered_by,started_at,finished_at) VALUES
                  ('a','ok','scheduled',now()-interval '10 minutes',now()-interval '9 minutes'),
                  ('b','ok','scheduled',now()-interval '8 minutes',now()-interval '7 minutes'),
                  ('child','interrupted','dependency',now()-interval '6 minutes',now()),
                  ('c','ok','manual',now(),now()), ('d','fetch_error','scheduled',now(),now())""")
            assert await btd6_sources.scheduled_success_ages(["a", "b", "c", "d"]) == {
                "a": 540.0
            }
            await conn.execute(
                """INSERT INTO settings_mutation_audit
                  (mutation_id,guild_id,subsystem,name,settings_key,prev_value_raw,new_value_raw,mutation_type)
                  VALUES ($1,1,'ai','switch','test','private','changed','set_value'),
                  ($1,2,'ai','switch','test','a','b','set_value'),
                  ($1,1,'ai','switch','test','a','a','set_value')""",
                uuid4(),
            )
            rows = await settings_audit.recent_metadata([1])
            assert len(rows) == 1 and rows[0]["name"] == "switch"
            assert "private" not in repr(rows) and "new_value_raw" not in rows[0]
            await conn.execute(f'DROP SCHEMA "{schema}" CASCADE')
    finally:
        await conn.close()

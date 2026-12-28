"""Isolated test database only. Never fall back to the worker connection."""

import os
from dataclasses import astuple, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest

from core.runtime import usage
from services import usage_service
from utils.db import usage as db


async def test_migrate_replay_read_restart_retention_and_self(monkeypatch):
    dsn = os.getenv("USAGE_TEST_DB_DSN")
    if not dsn:
        pytest.skip("USAGE_TEST_DB_DSN requires isolated PostgreSQL")
    schema = "meter_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    try:
        await admin.execute(f'CREATE SCHEMA "{schema}"')
        migrations = Path(__file__).resolve().parents[3] / "disbot" / "migrations"
        sql = next(migrations.glob("*_usage_events.sql")).read_text(encoding="utf-8")
        options = dict(min_size=1, max_size=3, server_settings={"search_path": schema})
        now = datetime.now(timezone.utc)
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        async with asyncpg.create_pool(dsn, **options) as pool:
            monkeypatch.setattr(db.pool, "get", lambda: pool)
            await pool.execute(sql)
            await pool.execute(sql)
            await pool.execute(
                next(migrations.glob("*_ai_image_usage.sql")).read_text(
                    encoding="utf-8"
                )
            )
            await pool.execute("""INSERT INTO ai_image_usage (request_key,guild_id,user_id,source,profile,reserved_tenths)
                      VALUES ('a',1,21,'manual','quick',576), ('b',2,22,'manual','quality',1042)""")
            event = usage.Event(
                uuid4(),
                uuid4(),
                start,
                1,
                "member",
                "provider",
                "text.general",
                "ok",
                provider="anthropic",
                fresh=0,
                cached=13,
                written=2,
                output=5,
                input_total=15,
            )
            rows = [
                astuple(event),
                astuple(replace(event, event_id=uuid4(), guild=2, output=None)),
                astuple(
                    replace(
                        event, event_id=uuid4(), occurred=start - timedelta(days=30)
                    )
                ),
            ]
            await db.insert(rows)
            await db.insert(rows)
        async with asyncpg.create_pool(dsn, **options) as pool:
            monkeypatch.setattr(db.pool, "get", lambda: pool)
            assert await pool.fetchval("SELECT COUNT(*) FROM usage_events") == 3
            assert await db.member_images(21) == 1
            assert (await db.reservations(start, start + timedelta(days=1), 1))[
                "tenths"
            ] == 576
            monkeypatch.setattr(
                usage_service.config, "is_platform_owner", lambda u: u == 7
            )
            report = await usage_service.overview(7, 1, 1)
            assert (
                report.providers.total() == 1
                and report.tokens["fresh"] == 0
                and report.incomplete == 0
            )
            assert report.budget.today_images == 2
            assert report.timeline == {0: usage_service.Interval(0, 1, None, None)}
            all_servers = await usage_service.overview(7, 30)
            assert all_servers.providers.total() == 2 and all_servers.incomplete == 1
            assert all_servers.timeline == {
                29: usage_service.Interval(0, 2, None, None)
            }
            await db.insert(
                [
                    astuple(
                        replace(
                            event,
                            event_id=uuid4(),
                            kind="command",
                            count=3,
                            occurred=start + timedelta(minutes=15),
                        )
                    ),
                    astuple(
                        replace(
                            event,
                            event_id=uuid4(),
                            kind="sample",
                            rss_bytes=4096,
                            pool_busy=2,
                            guild=None,
                            occurred=start + timedelta(minutes=46),
                        )
                    ),
                ]
            )
            timed = usage_service.Report(1, start, False)
            for row in await db.summary(start, start + timedelta(days=1), None):
                timed.add(row)
            assert sorted(timed.timeline) == [0, 1, 3]
            assert timed.timeline[1].actions == timed.activity.total() == 3
            assert timed.timeline[3] == usage_service.Interval(0, 0, 4096, 2)
            assert timed.providers.total() == 2
            await db.prune(start - timedelta(days=29))
            assert await pool.fetchval("SELECT COUNT(*) FROM usage_events") == 4
            assert await pool.fetchval("SELECT COUNT(*) FROM ai_image_usage") == 2
            # A missing receipt must not suppress the short and long estimates.
            await db.insert(
                [
                    astuple(
                        replace(
                            event,
                            event_id=uuid4(),
                            guild=3,
                            model="claude-haiku-5-5",
                            fresh=99_985,
                            input_total=total,
                            written=total - 99_998,
                            output=output,
                        )
                    )
                    for total, output in [
                        (100_000, 5),
                        (100_000, 5),
                        (100_001, 5),
                        (100_001, None),
                    ]
                ]
            )
            priced = usage_service.Report(1, start, True)
            for row in await db.summary(start, start + timedelta(days=1), 3):
                priced.add(row)
            assert priced.timeline == {0: usage_service.Interval(0, 4, None, None)}
            assert (priced.text_calls, priced.priced_calls, priced.incomplete) == (
                4,
                3,
                1,
            )
            assert priced.estimated_nano_usd == (
                2 * (99_985 * 100 + 13 * 10 + 2 * 125 + 5 * 500)
                + 99_985 * 500
                + 13 * 50
                + 3 * 625
                + 5 * 2500
            )
            from types import SimpleNamespace

            from core.runtime import usage_commands
            from services.usage_writer import Writer

            writer = Writer()
            monkeypatch.setattr(usage, "sink", writer.offer)
            command = SimpleNamespace(qualified_name="inventory")
            press = SimpleNamespace(id=101, guild_id=7, command=command)
            ctx = SimpleNamespace(interaction=press, command=command)
            usage_commands.prefix(ctx)
            usage_commands.slash(press, "ok")
            for _ in range(2):
                with usage.direct(
                    SimpleNamespace(id=102, guild_id=7), "economy.inventory"
                ):
                    pass
            with usage.direct(
                SimpleNamespace(id=103, guild_id=7), "treasury.modal"
            ) as obs:
                obs.outcome = "denied"
            with (
                pytest.raises(RuntimeError),
                usage.direct(SimpleNamespace(id=104, guild_id=7), "treasury.refresh"),
            ):
                raise RuntimeError("test")
            assert (
                await pool.fetchval("SELECT count(*) FROM usage_events WHERE guild=7")
                == 0
            )
            await writer.flush()
            assert not writer.pending
            assert (
                await pool.fetchval("SELECT count(*) FROM usage_events WHERE guild=7")
                == 4
            )
        async with asyncpg.create_pool(dsn, **options) as pool:
            monkeypatch.setattr(db.pool, "get", lambda: pool)
            report = await usage_service.overview(7, 1, 7)
            assert report.activity == {"ok": 2, "denied": 1, "error": 1}
            assert report.features["economy.inventory"] == 1
    finally:
        await admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.close()

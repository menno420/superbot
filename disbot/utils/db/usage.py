"""Batch persistence and aggregate reads. No per-member drill-down."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from utils.db import pool

_INSERT = """
    INSERT INTO usage_events
        (event_id, root, occurred, guild, actor, kind, feature, outcome,
         duration_ms, provider, model, fresh, cached, written, output,
         input_total, neuron_tenths, rss_bytes, pool_busy, count, version)
    VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20,$21)
    ON CONFLICT (event_id) DO NOTHING
"""


async def insert(rows: list[tuple]) -> None:
    if rows:
        await pool.get().executemany(_INSERT, rows)


async def prune(before: datetime) -> None:
    # Bounded even after an extended outage. Never prune the quota ledger.
    await pool.execute(
        """DELETE FROM usage_events WHERE event_id IN
           (SELECT event_id FROM usage_events WHERE occurred < $1 ORDER BY occurred LIMIT 5000)""",
        (before,),
    )


async def summary(
    start: datetime, end: datetime, guild: int | None
) -> list[dict[str, Any]]:
    # One scan, two independent groupings. The timeline adds at most 96 rows,
    # without multiplying every provider, feature and model by the time axis.
    # Group complete submissions by prompt length *before* adding tokens.
    # An incomplete receipt must not hide a priced call in the same interval.
    minutes = 15 if end - start <= timedelta(days=1) else 1440
    return await pool.fetchall(
        """SELECT kind, feature, outcome, provider, model, SUM(count) AS n,
                  MIN(input_total) AS min_input, MAX(input_total) AS max_input,
                  CASE
                      WHEN kind <> 'provider' OR feature NOT LIKE 'text.%' THEN NULL
                      WHEN fresh IS NULL OR cached IS NULL OR output IS NULL
                          OR input_total IS NULL OR input_total <= 0
                          OR LEAST(fresh, cached, written, output) < 0
                          OR ((provider='anthropic' OR model LIKE 'gpt-6%') AND written IS NULL)
                          OR input_total <> fresh::numeric + cached + COALESCE(written, 0)
                          THEN -1
                      WHEN input_total > 272000 THEN 2
                      WHEN input_total > 100000 THEN 1
                      ELSE 0
                  END AS prompt_band,
                  FLOOR(EXTRACT(EPOCH FROM (occurred - $1::timestamptz))
                        / ($4::integer * 60))::integer AS bucket,
                  SUM(count) FILTER (WHERE kind IN ('command','interaction','job')) AS actions,
                  SUM(count) FILTER (WHERE kind='provider') AS calls,
                  MIN(occurred) AS first_at, MAX(occurred) AS last_at,
                  SUM(fresh) AS fresh, SUM(cached) AS cached, SUM(written) AS written,
                  SUM(output) AS output, SUM(input_total) AS input_total,
                  SUM(neuron_tenths) AS tenths,
                  MAX(rss_bytes) AS peak_rss, MAX(pool_busy) AS peak_busy,
                  MAX(duration_ms) AS slowest_ms
             FROM usage_events WHERE occurred >= $1 AND occurred < $2
               AND ($3::bigint IS NULL OR guild=$3)
             GROUP BY GROUPING SETS ((kind, feature, outcome, provider, model, prompt_band), (bucket))""",
        (start, end, guild, minutes),
    )


async def reservations(
    start: datetime, end: datetime, guild: int | None
) -> dict[str, Any]:
    row = await pool.fetchone(
        """SELECT COUNT(*) AS images, COALESCE(SUM(reserved_tenths),0) AS tenths
           FROM ai_image_usage WHERE usage_day >= ($1::timestamptz AT TIME ZONE 'UTC')::date
             AND created_at >= $1 AND created_at < $2 AND ($3::bigint IS NULL OR guild_id=$3)""",
        (start, end, guild),
    )
    if row is None:
        raise RuntimeError("Image totals unavailable")
    return row


def busy_connections() -> int:
    db_pool = pool.get()
    return int(db_pool.get_size() - db_pool.get_idle_size())


async def member_images(user: int) -> int:
    return int(
        await pool.get().fetchval(
            """SELECT COUNT(*) FROM ai_image_usage
           WHERE usage_day=(NOW() AT TIME ZONE 'UTC')::date
             AND source='manual' AND user_id=$1""",
            user,
        )
    )

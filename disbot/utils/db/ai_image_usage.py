"""Atomic global/source limits, shared across models, guilds and workers."""

from __future__ import annotations

from utils.db import pool

# Independent transaction lock from the schema migration runner.
_LOCK = 0x6169696D616765
DAILY_TENTHS = 90_000  # 9,000 neurons; preserve 1,000 account-level headroom.
SOURCE_TENTHS = {"manual": 60_000, "adventure": 30_000}
DAILY_MEMBER_JOBS = 10
MAX_CONCURRENT = 2


async def reserve(
    *,
    request_key: str,
    guild_id: int,
    user_id: int | None,
    source: str,
    profile: str,
    cost: int,
) -> str:
    """Reserve before external calls; all admitted attempts count conservatively.

    The transaction ends before contacting any provider. A recently pending
    row is a global in-flight lease; crashes leave it until the 120s expiry,
    well beyond the gateway's bounded 65s external call window. Reservations
    are not refunded on errors, ambiguous timeouts or moderator rejection.
    """
    if (
        source not in SOURCE_TENTHS
        or cost <= 0
        or (source == "manual") != (user_id is not None)
    ):
        raise ValueError("invalid image reservation")
    async with pool.get().acquire() as conn, conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock($1)", _LOCK)
        if await conn.fetchval(
            "SELECT EXISTS(SELECT 1 FROM ai_image_usage WHERE request_key=$1)",
            request_key,
        ):
            return "duplicate"
        active = await conn.fetchval(
            "SELECT COUNT(*) FROM ai_image_usage WHERE status='pending' "
            "AND created_at > NOW() - INTERVAL '120 seconds'",
        )
        if active >= MAX_CONCURRENT:
            return "busy"
        totals = await conn.fetchrow(
            """SELECT COALESCE(SUM(reserved_tenths), 0) AS units,
                      COALESCE(SUM(reserved_tenths) FILTER (WHERE source=$2), 0) AS source_units,
                      COUNT(*) FILTER (WHERE source='manual' AND user_id=$1) AS member_jobs
                 FROM ai_image_usage
                WHERE usage_day = (NOW() AT TIME ZONE 'UTC')::date""",
            user_id,
            source,
        )
        if totals["units"] + cost > DAILY_TENTHS:
            return "daily_limit"
        if totals["source_units"] + cost > SOURCE_TENTHS[source]:
            return "source_limit"
        if source == "manual" and totals["member_jobs"] >= DAILY_MEMBER_JOBS:
            return "member_limit"
        await conn.execute(
            """INSERT INTO ai_image_usage
               (request_key, guild_id, user_id, source, profile, reserved_tenths)
               VALUES ($1, $2, $3, $4, $5, $6)""",
            request_key,
            guild_id,
            user_id,
            source,
            profile,
            cost,
        )
    return "reserved"


async def settle(request_key: str, status: str) -> None:
    """Set the outcome once, without changing charged reservation units."""
    if status not in {"success", "blocked", "unavailable"}:
        raise ValueError("invalid image outcome")
    await pool.get().execute(
        """UPDATE ai_image_usage SET status=$2, settled_at=NOW()
            WHERE request_key=$1 AND status='pending'""",
        request_key,
        status,
    )

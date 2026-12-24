"""Atomic global pilot limits, shared across modes, guilds and workers."""

from __future__ import annotations

from utils.db import pool

# Independent transaction lock from the schema migration runner.
_LOCK = 0x6169696D616765
DAILY_TENTHS = 10_000  # 1,000 estimated neurons; 10% of the free account quota.
DAILY_JOBS = 10
DAILY_MEMBER_JOBS = 2


async def reserve(
    *,
    request_id: int,
    guild_id: int,
    user_id: int,
    profile: str,
    cost: int,
) -> str:
    """Reserve before external calls; all admitted attempts count conservatively.

    The transaction ends before contacting any provider. A recently pending
    row is a global in-flight lease; crashes leave it until the 120s expiry,
    well beyond the gateway's bounded 65s external call window. Reservations
    are not refunded on errors, ambiguous timeouts or moderator rejection.
    """
    async with pool.get().acquire() as conn, conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock($1)", _LOCK)
        if await conn.fetchval(
            "SELECT EXISTS(SELECT 1 FROM ai_image_usage WHERE request_id=$1)",
            request_id,
        ):
            return "duplicate"
        if await conn.fetchval(
            "SELECT EXISTS(SELECT 1 FROM ai_image_usage WHERE status='pending' "
            "AND created_at > NOW() - INTERVAL '120 seconds')",
        ):
            return "busy"
        totals = await conn.fetchrow(
            """SELECT COUNT(*) AS jobs, COALESCE(SUM(reserved_tenths), 0) AS units,
                      COUNT(*) FILTER (WHERE user_id=$1) AS member_jobs
                 FROM ai_image_usage
                WHERE usage_day = (NOW() AT TIME ZONE 'UTC')::date""",
            user_id,
        )
        if totals["jobs"] >= DAILY_JOBS or totals["units"] + cost > DAILY_TENTHS:
            return "daily_limit"
        if totals["member_jobs"] >= DAILY_MEMBER_JOBS:
            return "member_limit"
        await conn.execute(
            """INSERT INTO ai_image_usage
               (request_id, guild_id, user_id, profile, reserved_tenths)
               VALUES ($1, $2, $3, $4, $5)""",
            request_id,
            guild_id,
            user_id,
            profile,
            cost,
        )
    return "reserved"


async def settle(request_id: int, status: str) -> None:
    """Set the outcome once, without changing charged reservation units."""
    if status not in {"success", "blocked", "unavailable"}:
        raise ValueError("invalid image outcome")
    await pool.get().execute(
        """UPDATE ai_image_usage SET status=$2, settled_at=NOW()
            WHERE request_id=$1 AND status='pending'""",
        request_id,
        status,
    )

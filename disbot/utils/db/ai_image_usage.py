"""Atomic global/source limits, shared across models, guilds and workers."""

from __future__ import annotations

from dataclasses import dataclass

from utils.db import pool

# Independent transaction lock from the schema migration runner.
_LOCK = 0x6169696D616765
SOURCES = ("manual", "adventure")
MAX_CONCURRENT = 2


@dataclass(frozen=True)
class Limits:
    """What may be reserved, in tenths of a neuron (jobs for a member).

    ``source`` and ``server`` are about the source of this request.
    """

    monthly: int
    daily: int
    source: int
    server: int
    member_jobs: int


_USAGE_SQL = """SELECT COALESCE(SUM(reserved_tenths), 0) AS month_units,
                      COALESCE(SUM(reserved_tenths) FILTER (WHERE is_today), 0) AS units,
                      COALESCE(SUM(reserved_tenths)
                          FILTER (WHERE is_today AND source=$2), 0) AS source_units,
                      COALESCE(SUM(reserved_tenths)
                          FILTER (WHERE is_today AND source=$2 AND guild_id=$3), 0)
                          AS server_units,
                      COUNT(*) FILTER (WHERE is_today AND source='manual' AND user_id=$1)
                          AS member_jobs
                 FROM (SELECT *, usage_day = (NOW() AT TIME ZONE 'UTC')::date AS is_today
                         FROM ai_image_usage
                        WHERE usage_day >=
                              date_trunc('month', NOW() AT TIME ZONE 'UTC')::date) AS used"""


def _limit_reason(
    totals: dict[str, int], source: str, cost: int, jobs: int, limits: Limits
) -> str | None:
    if totals["month_units"] + cost > limits.monthly:
        return "monthly_limit"
    if totals["units"] + cost > limits.daily:
        return "daily_limit"
    if totals["source_units"] + cost > limits.source:
        return "source_limit"
    # The member's own limit first: it is the one they can understand.
    if source == "manual" and totals["member_jobs"] + jobs > limits.member_jobs:
        return "member_limit"
    if totals["server_units"] + cost > limits.server:
        return "server_limit"
    return None


async def manual_batch_denial(
    *, guild_id: int, user_id: int, cost: int, jobs: int, limits: Limits
) -> str | None:
    """Read-only snapshot. Each job still requires atomic reserve at dispatch."""
    if cost <= 0 or jobs <= 0:
        raise ValueError("invalid batch")
    totals = await pool.get().fetchrow(_USAGE_SQL, user_id, "manual", guild_id)
    return _limit_reason(dict(totals), "manual", cost, jobs, limits)


async def reserve(
    *,
    request_key: str,
    guild_id: int,
    user_id: int | None,
    source: str,
    profile: str,
    cost: int,
    limits: Limits,
) -> str:
    """Reserve before external calls; all admitted attempts count conservatively.

    The transaction ends before contacting any provider. A recently pending
    row is a global in-flight lease; crashes leave it until the 120s expiry,
    well beyond the gateway's bounded 65s external call window. Reservations
    are not refunded on errors, ambiguous timeouts or moderator rejection.
    """
    if (
        source not in SOURCES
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
        totals = await conn.fetchrow(_USAGE_SQL, user_id, source, guild_id)
        denial = _limit_reason(dict(totals), source, cost, 1, limits)
        if denial:
            return denial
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


async def totals() -> dict[str, int]:
    """Reserved tenths and admitted images, today and this month, all servers."""
    row = await pool.get().fetchrow(
        """SELECT COALESCE(SUM(reserved_tenths) FILTER (WHERE is_today), 0) AS today,
                  COALESCE(SUM(reserved_tenths)
                      FILTER (WHERE is_today AND source='manual'), 0) AS today_manual,
                  COALESCE(SUM(reserved_tenths)
                      FILTER (WHERE is_today AND source='adventure'), 0) AS today_adventure,
                  COUNT(*) FILTER (WHERE is_today) AS today_images,
                  COALESCE(SUM(reserved_tenths), 0) AS month,
                  COUNT(*) AS month_images
             FROM (SELECT *, usage_day = (NOW() AT TIME ZONE 'UTC')::date AS is_today
                     FROM ai_image_usage
                    WHERE usage_day >=
                          date_trunc('month', NOW() AT TIME ZONE 'UTC')::date) AS used""",
    )
    return {key: int(value) for key, value in row.items()}


async def settle(request_key: str, status: str) -> None:
    """Set the outcome once, without changing charged reservation units."""
    if status not in {"success", "blocked", "unavailable"}:
        raise ValueError("invalid image outcome")
    updated = await pool.get().execute(
        """UPDATE ai_image_usage SET status=$2, settled_at=NOW()
            WHERE request_key=$1 AND status='pending'""",
        request_key,
        status,
    )
    if updated != "UPDATE 1":
        raise RuntimeError("Image reservation not settled")

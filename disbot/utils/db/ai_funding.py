"""Spending ledger. Lock funding first, then attempts. No network calls."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from utils.db import pool


@dataclass(frozen=True)
class Attempt:
    """One immutable provider submission, including a retry or tool hop."""

    period: UUID
    task: UUID
    key: UUID
    version: str
    bound: int
    source: str | None = None


def available(amount: int, remaining: int, external: int, owed: int) -> int:
    """Keep at least 20 percent, even for fractional micro-dollar floors."""
    if min(amount, remaining, external, owed) < 0 or remaining > amount:
        return 0
    return max(0, remaining - (amount - 4 * amount // 5) - external - owed)


async def _lock(conn: Any, period: UUID) -> Any:
    return await conn.fetchrow(
        "SELECT * FROM ai_funding WHERE period_id=$1 FOR UPDATE",
        period,
    )


async def _current(conn: Any, period: UUID) -> bool:
    return bool(
        await conn.fetchval(
            """
            SELECT NOT f.paused AND f.observed <= clock_timestamp()
                AND clock_timestamp() < f.fresh_until
                AND NOT EXISTS (
                    SELECT 1 FROM ai_attempts
                    WHERE period_id=f.period_id AND state='uncertain'
                )
                AND f.remaining::numeric - f.external_hold
                    - GREATEST(CEIL(f.amount::numeric / 5),
                        CASE WHEN source='anthropic' THEN 15000000 ELSE 0 END) >= (
                        SELECT COALESCE(SUM(COALESCE(actual, bound)),0)
                        FROM ai_attempts WHERE period_id=f.period_id
                        AND NOT reflected AND state <> 'released'
                    )
                AND NOT EXISTS (
                    SELECT 1 FROM ai_funding other
                    WHERE other.scope_id=f.scope_id AND other.period_id<>f.period_id
                      AND other.starts < f.expires AND f.starts < other.expires
                )
            FROM ai_funding f WHERE f.period_id=$1
            """,
            period,
        ),
    )


async def reserve(attempt: Attempt) -> bool:
    """Reject unknown, stale, overlapping or overdrawn grants and reused keys."""
    if attempt.bound <= 0 or not attempt.version.strip():
        return False
    async with pool.get().acquire() as conn, conn.transaction():
        row = await _lock(conn, attempt.period)
        if not row or not await _current(conn, attempt.period):
            return False
        if attempt.source is not None and row["source"] != attempt.source:
            return False
        owed = await conn.fetchval(
            """
            SELECT COALESCE(SUM(COALESCE(actual, bound)),0)
            FROM ai_attempts
            WHERE period_id=$1 AND NOT reflected AND state <> 'released'
            """,
            attempt.period,
        )
        room = available(
            row["amount"],
            row["remaining"],
            row["external_hold"],
            int(owed),
        )
        if row["source"] == "anthropic":
            room = min(
                room, row["remaining"] - row["external_hold"] - int(owed) - 15_000_000
            )
        if attempt.bound > room:
            return False
        return bool(
            await conn.fetchval(
                """
                INSERT INTO ai_attempts
                    (period_id, task_id, attempt_id, price_version, bound, state)
                VALUES ($1,$2,$3,$4,$5,'held')
                ON CONFLICT DO NOTHING RETURNING TRUE
                """,
                attempt.period,
                attempt.task,
                attempt.key,
                attempt.version,
                attempt.bound,
            ),
        )


async def transition(attempt: Attempt, state: str, actual: int | None = None) -> bool:
    """Only the winner of held -> submitted may dispatch. A crash keeps the hold."""
    allowed = {
        "submitted": ["held"],
        "released": ["held"],
        "uncertain": ["submitted"],
        "settled": ["submitted", "uncertain"],
    }
    if state not in allowed or (actual is not None) != (state == "settled"):
        raise ValueError("invalid transition")
    if actual is not None and (type(actual) is not int or actual < 0):
        raise ValueError("invalid settlement")
    async with pool.get().acquire() as conn, conn.transaction():
        row = await _lock(conn, attempt.period)
        if not row or (attempt.source is not None and row["source"] != attempt.source):
            return False
        if state == "submitted" and not await _current(conn, attempt.period):
            return False
        changed = await conn.fetchval(
            """
            UPDATE ai_attempts SET state=$6, actual=$7,
                settled_at=CASE WHEN $6='settled' THEN clock_timestamp() END
            WHERE period_id=$1 AND task_id=$2 AND attempt_id=$3
                AND price_version=$4 AND bound=$5 AND state=ANY($8::text[])
            RETURNING TRUE
            """,
            attempt.period,
            attempt.task,
            attempt.key,
            attempt.version,
            attempt.bound,
            state,
            actual,
            allowed[state],
        )
        if changed and actual is not None and actual > attempt.bound:
            await conn.execute(
                "UPDATE ai_funding SET paused=TRUE WHERE period_id=$1",
                attempt.period,
            )
        return bool(changed)


async def reconcile(
    period: UUID,
    observed: datetime,
    fresh_until: datetime,
    remaining: int,
    external: int,
    covered: tuple[UUID, ...],
) -> bool:
    """Trusted watermark only. Never infer coverage from timestamps alone."""
    async with pool.get().acquire() as conn, conn.transaction():
        row = await _lock(conn, period)
        if not row or observed <= row["observed"]:
            return False
        if not observed < fresh_until <= row["expires"]:
            return False
        if observed > await conn.fetchval("SELECT clock_timestamp()"):
            return False
        if not 0 <= remaining <= row["remaining"] or external < 0:
            return False
        amounts = await conn.fetch(
            """
            SELECT actual FROM ai_attempts
            WHERE period_id=$1 AND attempt_id=ANY($2::uuid[]) AND NOT reflected
                AND state='settled' AND settled_at <= $3
            """,
            period,
            covered,
            observed,
        )
        delta = row["remaining"] - remaining
        consumed = sum(a["actual"] for a in amounts)
        outside = max(0, row["external_hold"] - external)
        if len(amounts) != len(covered) or consumed + outside > delta:
            return False
        await conn.execute(
            """
            UPDATE ai_funding SET remaining=$2, external_hold=$3,
                observed=$4, fresh_until=$5 WHERE period_id=$1
            """,
            period,
            remaining,
            external,
            observed,
            fresh_until,
        )
        await conn.execute(
            """
            UPDATE ai_attempts SET reflected=TRUE
            WHERE period_id=$1 AND attempt_id=ANY($2::uuid[])
            """,
            period,
            covered,
        )
        return True

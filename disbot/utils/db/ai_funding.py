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
    source: str
    actor_key: UUID
    guild_key: UUID


def _room(
    amount: int, remaining: int, external: int, owed: int, *, floor: int = 0
) -> int:
    """Preserve a deficit so a previously held submission can be stopped."""
    return remaining - max(amount - 4 * amount // 5, floor) - external - owed


def available(amount: int, remaining: int, external: int, owed: int) -> int:
    """Keep at least 20 percent, even for fractional micro-dollar floors."""
    if min(amount, remaining, external, owed) < 0 or remaining > amount:
        return 0
    return max(0, _room(amount, remaining, external, owed))


async def _lock(conn: Any, period: UUID) -> Any:
    # Serialize rollover with submissions on the previous period too. Acquire
    # every row of the opaque scope in the same order, then inspect liabilities
    # in a new READ COMMITTED statement once any earlier writer has committed.
    rows = await conn.fetch(
        """
        SELECT * FROM ai_funding WHERE scope_id=(
            SELECT scope_id FROM ai_funding WHERE period_id=$1
        ) ORDER BY period_id FOR UPDATE
        """,
        period,
    )
    return next((row for row in rows if row["period_id"] == period), None)


async def _current(conn: Any, row: Any, attempt: Attempt, *, new: bool) -> bool:
    """Hold and submit use the same policy. A held attempt is already counted."""
    if (
        not row
        or row["paused"]
        or row["source"] != attempt.source
        or row["price_version"] != attempt.version
    ):
        return False
    # Cover all non-released liabilities. The provider watermark absorbs a
    # settled debit only for global balance, never for a period sublimit.
    totals = await conn.fetchrow(
        """
        SELECT COALESCE(SUM(cost) FILTER (WHERE NOT reflected),0) AS owed,
               COALESCE(SUM(cost) FILTER (WHERE task_id=$2),0) AS task,
               COALESCE(SUM(cost) FILTER (WHERE actor_key=$3),0) AS actor,
               COALESCE(SUM(cost) FILTER (WHERE guild_key=$4),0) AS guild,
               BOOL_OR(state='uncertain') AS uncertain
        FROM (
            SELECT COALESCE(actual, bound) AS cost, *
            FROM ai_attempts WHERE period_id=$1 AND state <> 'released'
        ) a
        """,
        attempt.period,
        attempt.task,
        attempt.actor_key,
        attempt.guild_key,
    )
    room = _room(
        row["amount"],
        row["remaining"],
        row["external_hold"],
        int(totals["owed"]),
        floor=15_000_000 if row["source"] == "anthropic" else 0,
    )
    extra = attempt.bound if new else 0
    if (
        totals["uncertain"]
        or extra > room
        or int(totals["task"]) + extra > row["request_cap"]
        or int(totals["actor"]) + extra > row["actor_cap"]
        or int(totals["guild"]) + extra > row["guild_cap"]
    ):
        return False
    return bool(
        await conn.fetchval(
            """
            SELECT f.observed <= clock_timestamp() AND clock_timestamp() < f.fresh_until
                AND NOT EXISTS (
                    SELECT 1 FROM ai_funding other
                    WHERE other.scope_id=f.scope_id AND other.period_id<>f.period_id
                      AND ((other.starts < f.expires AND f.starts < other.expires)
                           OR (other.starts < f.starts AND (other.paused OR EXISTS (
                               SELECT 1 FROM ai_attempts WHERE period_id=other.period_id
                                 AND (state IN ('submitted','uncertain') OR
                                      (NOT reflected AND settled_at >= other.expires))
                           ))))
                )
            FROM ai_funding f WHERE f.period_id=$1
            """,
            attempt.period,
        ),
    )


async def reserve(attempt: Attempt) -> bool:
    """Reject unknown, stale, overlapping or overdrawn grants and reused keys."""
    if (
        type(attempt.bound) is not int
        or attempt.bound <= 0
        or not attempt.version.strip()
    ):
        return False
    async with (
        pool.get().acquire() as conn,
        conn.transaction(isolation="read_committed"),
    ):
        row = await _lock(conn, attempt.period)
        if not await _current(conn, row, attempt, new=True):
            return False
        return bool(
            await conn.fetchval(
                """
                INSERT INTO ai_attempts
                    (period_id, task_id, attempt_id, price_version, bound, actor_key, guild_key, state)
                VALUES ($1,$2,$3,$4,$5,$6,$7,'held')
                ON CONFLICT DO NOTHING RETURNING TRUE
                """,
                attempt.period,
                attempt.task,
                attempt.key,
                attempt.version,
                attempt.bound,
                attempt.actor_key,
                attempt.guild_key,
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
    async with (
        pool.get().acquire() as conn,
        conn.transaction(isolation="read_committed"),
    ):
        row = await _lock(conn, attempt.period)
        if not row or row["source"] != attempt.source:
            return False
        if state == "submitted" and not await _current(conn, row, attempt, new=False):
            return False
        changed = await conn.fetchval(
            """
            UPDATE ai_attempts SET state=$6, actual=$7,
                settled_at=CASE WHEN $6='settled' THEN clock_timestamp() END
            WHERE period_id=$1 AND task_id=$2 AND attempt_id=$3
                AND price_version=$4 AND bound=$5 AND state=ANY($8::text[])
                AND actor_key=$9 AND guild_key=$10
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
            attempt.actor_key,
            attempt.guild_key,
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
    """Trusted watermark only. Never infer coverage from timestamps alone.

    A debit settled after grant expiry cannot be absorbed by an earlier
    watermark. Accept its ID on a later period of the same funding scope
    and source only if the new balance drop also covers that debit.
    """
    if type(remaining) is not int or type(external) is not int:
        return False
    async with (
        pool.get().acquire() as conn,
        conn.transaction(isolation="read_committed"),
    ):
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
            SELECT a.actual
            FROM ai_attempts a
            JOIN ai_funding origin ON origin.period_id=a.period_id
            JOIN ai_funding target ON target.period_id=$1
            WHERE a.attempt_id=ANY($2::uuid[]) AND NOT a.reflected
                AND a.state='settled' AND a.settled_at <= $3
                AND (a.period_id=target.period_id OR (
                    origin.scope_id=target.scope_id AND origin.source=target.source
                    AND origin.expires <= target.starts AND a.settled_at >= origin.expires
                ))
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
            WHERE attempt_id=ANY($1::uuid[])
            """,
            covered,
        )
        return True

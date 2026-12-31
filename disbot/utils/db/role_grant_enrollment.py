"""Dormant Q-0293 enrollment primitives for the caller's short transaction.

A trusted caller fetches the member before opening the transaction. Its
consume_approval hook atomically spends a single-use authorization for that
exact join using this same connection, without Discord I/O. It must reject
expired or revoked decisions even after erasure. No writer enrolls on read.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from utils.db.role_grant_store import _lock_member, _needs_review, active_enrollment


def _identifier(value):
    return type(value) is int and 0 < value < 2**63


def _join(value):
    if type(value) is not tuple or len(value) != 3:
        return False
    guild, member, joined = value
    return (
        _identifier(guild)
        and _identifier(member)
        and type(joined) is datetime
        and joined.tzinfo is timezone.utc
        and joined.fold == 0
    )


async def read_active(conn, guild_id, member_id):
    """Read the independent active identity, never a caller-provided version."""
    if not _identifier(guild_id) or not _identifier(member_id):
        return None
    row = await active_enrollment(conn, guild_id, member_id)
    if row is None or not _join(tuple(row)[:3]) or not row["enrollment"].int:
        return None
    return tuple(row)


async def enroll(conn, requested, observed, *, consume_approval):
    """Only explicit enrollment may mint a token. Never return an existing one."""
    if (
        not conn.is_in_transaction()
        or not _join(requested)
        or not _join(observed)
        or requested != observed
    ):
        return None
    if await consume_approval(conn, requested) is not True:
        return None
    token = uuid4()
    created = await conn.fetchval(
        """INSERT INTO grant_member (guild_id, member_id, joined_at, enrollment)
           VALUES ($1,$2,$3,$4) ON CONFLICT DO NOTHING RETURNING true""",
        *requested,
        token,
    )
    return (*requested, token) if created else None


async def erase(conn, captured):
    """Cascade only a trusted erasure or departure bound to the original token."""
    if (
        not conn.is_in_transaction()
        or type(captured) is not tuple
        or len(captured) != 4
        or not _join(captured[:3])
        or not isinstance(captured[3], UUID)
        or not captured[3].int
        or not await _lock_member(conn, captured)
    ):
        return False
    return bool(
        await conn.fetchval(
            """DELETE FROM grant_member
               WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND enrollment=$4
               RETURNING true""",
            *captured,
        )
    )


async def writable_intake(conn):
    return (
        conn.is_in_transaction()
        and await conn.fetchval("SHOW transaction_isolation") == "read committed"
    )


async def insert_crossing(conn, *values):
    return await conn.fetchval(
        """INSERT INTO grant_earned_crossing
               (event,enrollment,target_id,revision,kind,chain_id,threshold_id,
                threshold,previous_value,current_value,config_revision,actor_id,eligible)
               VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)
               ON CONFLICT (enrollment,kind,chain_id,threshold_id) DO NOTHING
               RETURNING eligible""",
        *values,
    )


async def select_crossing(conn, event):
    return await conn.fetchrow(
        """SELECT t.guild_id,t.member_id,t.joined_at,t.role_id,
                  c.enrollment,c.revision,c.kind,c.chain_id,c.threshold_id,
                  c.threshold,c.previous_value,c.current_value,c.config_revision,c.actor_id
           FROM grant_earned_crossing c
           JOIN grant_target t ON t.target_id=c.target_id
           JOIN grant_member m USING (guild_id,member_id,joined_at)
           WHERE c.event=$1 AND c.enrollment=m.enrollment AND c.eligible
             AND c.captured_in IS DISTINCT FROM pg_current_xact_id_if_assigned()
             AND t.revision=c.revision AND NOT t.retired AND NOT t.revoked""",
        event,
    )


async def unsubmitted_crossings(conn, captured, *, after=None):
    """Return one bounded discovery page, never authority to grant or retry.

    An unsubmitted event has no reservation, refusal or sealed receipt.
    Re-scan from the start after a pass to catch concurrent inserts.
    Anything stale must go to review, never a refreshed request.
    """
    if (
        not await writable_intake(conn)
        or type(captured) is not tuple
        or len(captured) != 4
        or not _join(captured[:3])
        or not isinstance(captured[3], UUID)
        or not captured[3].int
        or (after is not None and not isinstance(after, UUID))
        or not await _lock_member(conn, captured)
    ):
        return None
    if await _needs_review(conn, captured[:3]):
        return None
    rows = await conn.fetch(
        """SELECT c.event, t.retired OR t.revoked OR c.revision<>t.revision AS stale
           FROM grant_earned_crossing c JOIN grant_target t USING (target_id)
           WHERE t.guild_id=$1 AND t.member_id=$2 AND t.joined_at=$3
             AND c.enrollment=$4 AND c.eligible
             AND c.captured_in IS DISTINCT FROM pg_current_xact_id_if_assigned()
             AND ($5::uuid IS NULL OR c.event>$5)
             AND NOT EXISTS (
                 SELECT FROM grant_request r WHERE r.guild_id=$1 AND r.member_id=$2
                   AND r.joined_at=$3 AND r.request_id=c.event
             )
           ORDER BY c.event LIMIT 33""",
        *captured,
        after,
    )
    return tuple((r["event"], r["stale"]) for r in rows[:32]), (
        rows[31]["event"] if len(rows) > 32 else None
    )

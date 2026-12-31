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
    await _lock_approval_scope(conn, requested)
    if await consume_approval(conn, requested) is not True:
        return None
    # No previously issued ticket may outlive another enrollment authority.
    await conn.execute(
        "DELETE FROM grant_enrollment_approval WHERE guild_id=$1 AND member_id=$2",
        *requested[:2],
    )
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


async def witnessed_tier(conn, enrollment, kind, chain_id, threshold_id):
    return await conn.fetchval(
        """SELECT true FROM grant_earned_crossing WHERE enrollment=$1
           AND kind=$2 AND chain_id=$3 AND threshold_id=$4""",
        enrollment,
        kind,
        chain_id,
        threshold_id,
    )


async def insert_crossing(conn, *values):
    return await conn.fetchval(
        """INSERT INTO grant_earned_crossing
               (event,enrollment,target_id,revision,kind,chain_id,threshold_id,
                threshold,previous_value,current_value,config_revision,actor_id,eligible,review_only)
               VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14)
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
             AND NOT c.review_only AND t.revision=c.revision
             AND NOT t.retired AND NOT t.revoked""",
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
        """SELECT c.event, c.review_only OR t.retired OR t.revoked OR c.revision<>t.revision AS stale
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


async def unresolved_earnings(conn, captured, *, after=None):
    """Private review only, including refused or sealed keys. Never dispatch.

    Return one bounded page under the original generation, even while staff
    holds block dispatch. The caller must authorize the staff reader.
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
    rows = await conn.fetch(
        """SELECT event, role_id, kind, threshold FROM grant_unrepresented_earnings
           WHERE enrollment=$1 AND ($2::uuid IS NULL OR event>$2)
             AND captured_in IS DISTINCT FROM pg_current_xact_id_if_assigned()
           ORDER BY event LIMIT 33""",
        captured[3],
        after,
    )
    return tuple(tuple(r) for r in rows[:32]), (
        rows[31]["event"] if len(rows) > 32 else None
    )


def _approved_scope(join, actor_id, role_ids):
    return (
        _join(join)
        and _identifier(actor_id)
        and type(role_ids) is tuple
        and 1 <= len(role_ids) <= 250
        and all(_identifier(role) and role != join[0] for role in role_ids)
        and role_ids == tuple(sorted(set(role_ids)))
    )


async def _lock_approval_scope(conn, join):
    # No membership row yet. Serialize issuance and consumption even when
    # the previous approval disappeared. Hash collisions only serialize work.
    await conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
        f"grant-enrollment:{join[0]}:{join[1]}",
    )


async def issue_approval(conn, join, actor_id, role_ids, *, authorized, decision):
    """Call only for a new trusted staff decision. Never retry by reissuing.

    Authenticate the original (opaque UUID, UTC decision instant) upstream.
    Never regenerate either on retry. Supply the exact sorted target IDs.
    A second decision requires cancellation or expiry of the first.
    """
    if (
        authorized is not True
        or not _approved_scope(join, actor_id, role_ids)
        or type(decision) is not tuple
        or len(decision) != 2
        or not isinstance(decision[0], UUID)
        or not decision[0].int
        or not _join((*join[:2], decision[1]))
        or decision[1] < join[2]
        or not await writable_intake(conn)
    ):
        return None
    await _lock_approval_scope(conn, join)
    expires = await conn.fetchval(
        """INSERT INTO grant_approval_replay (decision,expires_at)
           SELECT $1,$2::timestamptz + interval '5 minutes'
           WHERE $2 <= clock_timestamp()
             AND $2 + interval '5 minutes' > clock_timestamp()
           ON CONFLICT DO NOTHING RETURNING expires_at""",
        *decision,
    )
    if expires is None or await active_enrollment(conn, *join[:2]) is not None:
        return None
    return await conn.fetchval(
        """INSERT INTO grant_enrollment_approval
               (guild_id,member_id,joined_at,actor_id,role_ids,ticket,expires_at)
           SELECT $1,$2,$3,$4,$5,$6,$7 WHERE $7::timestamptz > clock_timestamp()
           ON CONFLICT DO NOTHING RETURNING ticket""",
        *join,
        actor_id,
        role_ids,
        uuid4(),
        expires,
    )


async def pending_approval(conn, join, *, erase_pending=False):
    """Trusted privacy operation for one exact join, with no ticket disclosure.

    None means unresolved (including a race won by active enrollment). Check
    the independent active token in the same transaction. An empty tuple
    means no pending record. Capture and erase together, never queue a bare
    join for delayed deletion. Bind delayed cancellation to a ticket instead.
    """
    if (
        not _join(join)
        or type(erase_pending) is not bool
        or not await writable_intake(conn)
    ):
        return None
    await _lock_approval_scope(conn, join)
    if await active_enrollment(conn, *join[:2]) is not None:
        return None
    row = await conn.fetchrow(
        """SELECT joined_at,role_ids,expires_at,ticket FROM grant_enrollment_approval
           WHERE guild_id=$1 AND member_id=$2 FOR UPDATE""",
        *join[:2],
    )
    if row is None:
        return ()
    if row["joined_at"] != join[2]:
        return None
    if erase_pending and not await cancel_approval(conn, join, row["ticket"]):
        return None
    return tuple(row["role_ids"]), row["expires_at"]


async def cancel_approval(conn, join, ticket):
    """Trusted cancellation, including departure or erasure before enrollment."""
    if (
        not _join(join)
        or not isinstance(ticket, UUID)
        or not ticket.int
        or not await writable_intake(conn)
    ):
        return False
    await _lock_approval_scope(conn, join)
    return bool(
        await conn.fetchval(
            """DELETE FROM grant_enrollment_approval
               WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND ticket=$4
               RETURNING true""",
            *join,
            ticket,
        )
    )


async def purge_expired_approvals(conn):
    """Count expired tickets and decision IDs removed, up to 32 of each."""
    if not await writable_intake(conn):
        return None
    decisions = await conn.fetch(
        """DELETE FROM grant_approval_replay WHERE decision IN (
               SELECT decision FROM grant_approval_replay
               WHERE expires_at <= statement_timestamp()
               ORDER BY expires_at,decision LIMIT 32 FOR UPDATE SKIP LOCKED
           ) RETURNING true"""
    )
    rows = await conn.fetch(
        """DELETE FROM grant_enrollment_approval WHERE ticket IN (
               SELECT ticket FROM grant_enrollment_approval
               WHERE expires_at <= statement_timestamp()
               ORDER BY expires_at,ticket LIMIT 32 FOR UPDATE SKIP LOCKED
           ) RETURNING true"""
    )
    return len(rows) + len(decisions)


async def provision_enrollment(
    conn, requested, observed, actor_id, ticket, *, authorized, manageable_ids, held_ids
):
    """Redeem a committed decision once for exactly the observed empty targets.

    Trusted caller rechecks actor authority and fetches the join, exact
    manageable target IDs and full held role set before opening the transaction.
    Unknown or existing access must go to review. Never add a Discord role here.
    """
    if (
        authorized is not True
        or not _approved_scope(requested, actor_id, manageable_ids)
        or not _join(observed)
        or observed != requested
        or not isinstance(ticket, UUID)
        or not ticket.int
        or type(held_ids) is not frozenset
        or not all(_identifier(role) for role in held_ids)
        or not held_ids.isdisjoint(manageable_ids)
        or not await writable_intake(conn)
    ):
        return None

    async def consume(tx, join):
        # enroll holds the scope lock. Never let a blocked DELETE redeem an
        # expired ticket using a clock reading from before a row-lock wait.
        if not await tx.fetchval(
            """SELECT true FROM grant_enrollment_approval
               WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND ticket=$4
               FOR UPDATE SKIP LOCKED""",
            *join,
            ticket,
        ):
            return False
        return await tx.fetchval(
            """DELETE FROM grant_enrollment_approval
               WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND actor_id=$4
                 AND ticket=$5 AND role_ids=$6 AND expires_at>clock_timestamp()
                 AND issued_in IS DISTINCT FROM pg_current_xact_id_if_assigned()
               RETURNING true""",
            *join,
            actor_id,
            ticket,
            manageable_ids,
        )

    async with conn.transaction():
        member = await enroll(conn, requested, observed, consume_approval=consume)
        if member is not None:
            await conn.execute(
                """INSERT INTO grant_target (guild_id,member_id,joined_at,role_id)
                   SELECT $1,$2,$3,r FROM unnest($4::bigint[]) AS roles(r) ORDER BY r""",
                *requested,
                manageable_ids,
            )
        return member

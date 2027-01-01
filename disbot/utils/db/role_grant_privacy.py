"""Dormant Q-0293 private reads for an authenticated, short transaction.

No connection, background task or delivery is registered here. Scope must
come from trusted ingress, never from a component or queued payload. Keep
the cursor on the server. Reauthorize at delivery and discard stale pages.
An already sent response cannot be recalled.
"""

from __future__ import annotations

import json

from utils.db.role_grant_store import (
    WINDOW,
    _lock_member,
    _membership,
    _needs_review,
    _review_id,
    _review_member,
)


def _scope(value):
    return type(value) is tuple and len(value) == 2 and all(map(_review_id, value))


def _target(value):
    return (
        type(value) is tuple
        and len(value) == 5
        and _review_member(_membership(value))
        and _review_id(value[3])
        and value[3] != value[0]
    )


class ExportTooLarge(Exception):
    """Stop instead of sending a partial export as if it were complete."""


async def _snapshot(db, member, *, after=0):
    """Read one bounded page plus overflow sentinels. Serialize no internal keys."""
    value = await db.fetchval(
        """SELECT jsonb_build_object(
               'guild_id', m.guild_id::text, 'member_id', m.member_id::text, 'joined_at', m.joined_at,
               'roles', ARRAY(SELECT jsonb_build_object(
                   'role_id', t.role_id::text, 'revoked', t.revoked, 'retired', t.retired,
                   'sources', ARRAY(SELECT jsonb_build_object(
                       'kind', s.kind, 'expires_at', s.expires_at) FROM grant_source s
                       WHERE s.target_id=t.target_id ORDER BY kind,source_key LIMIT 33),
                   'crossings', ARRAY(SELECT jsonb_build_object(
                       'kind', c.kind, 'threshold', c.threshold, 'before', c.previous_value,
                       'after', c.current_value, 'eligible_at_intake', c.eligible)
                       FROM grant_earned_crossing c WHERE c.target_id=t.target_id
                       AND c.enrollment=m.enrollment ORDER BY c.event LIMIT 33),
                   'operations', ARRAY(SELECT jsonb_build_object(
                       'action', o.action, 'kind', o.kind, 'status', o.status,
                       'deadline', o.deadline) FROM grant_operation o
                       WHERE o.target_id=t.target_id ORDER BY request_id LIMIT 33))
                   FROM grant_target t
                   WHERE (t.guild_id,t.member_id,t.joined_at)=(m.guild_id,m.member_id,m.joined_at)
                     AND t.role_id>$5 ORDER BY role_id LIMIT 9))::text
           FROM grant_member m
           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND enrollment=$4""",
        *member,
        after,
    )
    return value


async def member_page(conn, member, *, authenticated_scope, cursor=None):
    """Queue only a server-side cursor, never a payload. Reauthorize at each handoff.

    Return (private JSON, next cursor or None). No HTTP under lock. A response
    already in flight cannot be recalled. The cursor never goes to Discord.
    """
    if (
        not _review_member(member)
        or not _scope(authenticated_scope)
        or authenticated_scope != member[:2]
        or not conn.is_in_transaction()
    ):
        return None
    if await conn.fetchval("SHOW transaction_isolation") != "read committed":
        return None
    if not await _lock_member(conn, member) or await _needs_review(conn, member[:3]):
        return None
    version = await conn.fetchrow(
        """SELECT request_count,sealed_through,projection_revision FROM grant_member
           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND enrollment=$4""",
        *member,
    )
    fence = (member, tuple(version))
    if cursor is not None and (
        type(cursor) is not tuple
        or len(cursor) != 3
        or not _review_member(cursor[0])
        or type(cursor[1]) is not tuple
        or not all(type(v) is int for v in cursor[1])
        or cursor[:2] != fence
        or not _review_id(cursor[2])
    ):
        return None
    page = json.loads(await _snapshot(conn, member, after=cursor[2] if cursor else 0))
    roles = page["roles"]
    more = len(roles) > 8
    if more:
        roles.pop()
    for role in roles:
        if (
            len(role["sources"]) > 32
            or len(role["crossings"]) > 32
            or len(role["operations"]) > WINDOW
        ):
            raise ExportTooLarge
    payload = json.dumps(page)
    if len(payload.encode()) > 65536:
        raise ExportTooLarge
    return payload, (*fence, int(roles[-1]["role_id"])) if more else None


async def staff_diagnosis(conn, target, *, authenticated_scope, authorized_subject):
    """Trusted verifier supplies the fresh staff scope and exact Manage Roles subject."""
    if (
        not _target(target)
        or not _scope(authenticated_scope)
        or type(authorized_subject) is not tuple
        or len(authorized_subject) != 2
        or not _review_id(authorized_subject[0])
        or not _target(authorized_subject[1])
    ):
        return None
    guild, actor = authenticated_scope
    if guild != target[0] or authorized_subject != (actor, target):
        return None
    if (
        not conn.is_in_transaction()
        or await conn.fetchval("SHOW transaction_isolation") != "read committed"
    ):
        return None
    if not await _lock_member(conn, _membership(target)):
        return None
    if await _needs_review(conn, target[:3]):
        return "Role changes are paused for review. Check the original request and current roles. Do not retry."
    operation = await conn.fetchrow(
        """SELECT action, discord_delta FROM grant_operation JOIN grant_target USING(target_id)
           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND role_id=$4 AND status='pending'""",
        *target[:4],
    )
    if not operation:
        return None
    return (
        f"Member {target[1]}, role {target[3]}. Recorded {operation['action']} "
        f"(planned change: {operation['discord_delta']}). Discord outcome unknown. "
        "Check the member's roles and audit log for staff changes before deciding. Do not retry."
    )

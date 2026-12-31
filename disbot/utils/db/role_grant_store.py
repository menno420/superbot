"""Inert Q-0293 transaction primitives for separately reviewed storage.

No startup registration or live connection. Only the ledger service owns
the transaction around reserve, producer binding and whole-batch settlement.
Callers must never hold these locks over Discord I/O.
"""

from __future__ import annotations

from datetime import datetime, timezone
from itertools import islice
from uuid import UUID


def _membership(target):
    # The final field travels with the original callback. Never refresh it.
    guild, member, joined, _, enrollment = target
    return guild, member, joined, enrollment


async def _lock_member(conn, member):
    return await conn.fetchval(
        """SELECT true FROM grant_member
           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND enrollment=$4 FOR UPDATE""",
        *member,
    )


async def _lock(conn, target):
    return await conn.fetchrow(
        """SELECT target_id, revision, revoked, retired FROM grant_target
           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND role_id=$4
           FOR UPDATE""",
        *target[:4],
    )


# The producer must supply a durable event UUID at first intake, scoped to
# the captured enrollment. Never mint a new UUID on retry or re-enqueue.
WINDOW = 32


async def _needs_review(conn, member):
    """Check all open events and both directions of the receipt join. No LIMIT."""
    return await conn.fetchval(
        """WITH expected AS (
               SELECT ordinal, request_id, role_ids, evidence FROM grant_request
               WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND role_ids IS NOT NULL
           ), actual AS (
               SELECT * FROM grant_evidence WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3
           )
           SELECT EXISTS (
                   SELECT FROM grant_review_hold h WHERE h.enrollment=grant_member.enrollment
               ) OR request_count-sealed_through > $4
               OR cardinality(open_events) <> request_count-sealed_through
               OR open_events <> ARRAY(SELECT request_id FROM expected ORDER BY ordinal)
               OR EXISTS (
                   SELECT FROM grant_target t
                   WHERE t.guild_id=$1 AND t.member_id=$2 AND t.joined_at=$3
                     AND (t.state_witness <> jsonb_build_array(t.role_id, t.revision, t.revoked, t.retired, t.last_revoke)
                          OR t.last_revoke>t.revision
                          OR t.source_witness <> coalesce((SELECT s.snapshot FROM grant_live_sources s WHERE s.target_id=t.target_id),'[]'::jsonb))
               )
               OR EXISTS (
                   SELECT FROM expected FULL JOIN actual USING(request_id)
                   WHERE ordinal <= sealed_through OR ordinal > request_count
                      OR role_ids IS DISTINCT FROM recorded OR mixed OR uncertain
                      OR evidence IS DISTINCT FROM snapshot
               )
           FROM grant_member WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3""",
        *member,
        WINDOW,
    )


async def _record_evidence(conn, member, request):
    """Bind the plan and settlement under the same member lock as the write."""
    changed = await conn.fetchval(
        """UPDATE grant_request r SET evidence=e.snapshot FROM grant_evidence e
           WHERE (r.guild_id,r.member_id,r.joined_at,r.request_id)=($1,$2,$3,$4)
             AND (r.guild_id,r.member_id,r.joined_at,r.request_id)=
                 (e.guild_id,e.member_id,e.joined_at,e.request_id)
             AND r.role_ids=e.recorded RETURNING true""",
        *member,
        request,
    )
    if not changed:
        raise RuntimeError("Incomplete grant evidence")


async def _pending(conn, member):
    return await conn.fetchval(
        """SELECT true FROM grant_operation JOIN grant_target USING(target_id)
           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND status='pending'""",
        *member,
    )


class _RefusedError(Exception):
    """Roll back all new sub-operations together, even inside another transaction."""


def _intake_scope(request, steps):
    """Only a known event under exactly one enrollment may consume its key."""
    if not isinstance(request, UUID) or not request.int or not 1 <= len(steps) <= 25:
        return None
    scopes = set()
    for step in steps:
        if (
            type(step) not in (tuple, list)
            or not step
            or type(step[0]) not in (tuple, list)
        ):
            return None
        # A broken role is a payload error, not a missing enrollment.
        # Validate Target later so correcting a role cannot revive this event.
        guild, user, joined, _, generation = step[0]
        if any(
            type(value) is not int or not 0 < value < 2**63 for value in (guild, user)
        ):
            return None
        if not isinstance(joined, datetime) or joined.utcoffset() is None:
            return None
        if not isinstance(generation, UUID) or not generation.int:
            return None
        scopes.add((guild, user, joined.astimezone(timezone.utc), generation))
    return scopes.pop() if len(scopes) == 1 else None


def _freeze(step):
    target, revision, change, held, exclusive = step
    role_id = target[3]
    if (
        type(role_id) is not int
        or not 0 < role_id < 2**63
        or type(revision) is not int
        or not 0 <= revision < 2**63 - 1
        or type(held) is not bool
        or type(exclusive) is not bool
        or type(change) not in (tuple, list)
        or len(change) not in (3, 4)
    ):
        raise ValueError("Invalid grant step")
    action, kind, key, *times = change
    if (
        action not in {"add", "release", "expire", "revoke", "restore", "recalculate"}
        or type(kind) is not str
        or type(key) is not str
        or not key.strip()
        or len(key) > 160
        or "\x00" in key
        or (action == "expire" and not times)
        or (
            times
            and (
                action not in ("add", "expire")
                or kind != "timer"
                or not isinstance(times[0], datetime)
                or times[0].utcoffset() is None
            )
        )
    ):
        raise ValueError("Invalid grant operation")
    return (tuple(target), revision, tuple(change), held, exclusive)


async def _reserve(conn, request, steps, clock, decide):
    """Only 'reserved' permits first dispatch. Observations are never replay keys."""
    try:
        # Keep the captured scope and payload together even for a one-shot iterator.
        steps = tuple(islice(steps, 26))
        enrollment = _intake_scope(request, steps)
    except (ValueError, TypeError, OverflowError):
        return "blocked"
    if enrollment is None:
        return "blocked"
    member = enrollment[:3]
    # Freeze all valid intent fields before the first wait. Keep invalid
    # payloads out of planning, but preserve their verified scope for refusal.
    try:
        batch = tuple(sorted(map(_freeze, steps), key=lambda s: s[0][3]))
        if len({s[0][3] for s in batch}) != len(batch):
            batch = None
    except (ValueError, TypeError, OverflowError):
        batch = None
    async with conn.transaction():
        if await conn.fetchval("SHOW transaction_isolation") != "read committed":
            return "blocked"
        if not await _lock_member(conn, enrollment):
            return "missing"
        event = await conn.fetchrow(
            """SELECT role_ids FROM grant_request
               WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND request_id=$4""",
            *member,
            request,
        )
        damaged = await _needs_review(conn, member)
        if damaged and event is None:
            # Missing history is evidence to retain. Never fill a gap with
            # a new refusal if the original request is still witnessed.
            witnessed = await conn.fetchval(
                """SELECT $4 = ANY(open_events) OR EXISTS (
                       SELECT FROM grant_evidence
                       WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND request_id=$4
                   ) FROM grant_member WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3""",
                *member,
                request,
            )
            if witnessed:
                return "review"
        try:
            async with conn.transaction():
                if damaged:
                    raise _RefusedError("review")
                if batch is None:
                    raise _RefusedError("blocked")
                roles = [s[0][3] for s in batch]
                if event is not None:
                    if event["role_ids"] is None:
                        return "sealed"
                    if event["role_ids"] != roles:
                        return "mismatch"
                else:
                    if await _pending(conn, member):
                        raise _RefusedError("busy")
                    ordinal = await conn.fetchval(
                        """UPDATE grant_member SET request_count=request_count+1,
                                  open_events=array_append(open_events,$4)
                           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3
                             AND request_count-sealed_through < $5
                             AND request_count < 9223372036854775807 RETURNING request_count""",
                        *member,
                        request,
                        WINDOW,
                    )
                    if ordinal is None:
                        raise _RefusedError("review")
                    await conn.execute(
                        "INSERT INTO grant_request VALUES ($1,$2,$3,$4,$5,$6)",
                        *member,
                        request,
                        roles,
                        ordinal,
                    )
                statuses = set()
                for step in batch:
                    result = await _step(
                        conn,
                        request,
                        step,
                        decide,
                        replay=event is not None,
                        clock=clock,
                    )
                    if result == "unchanged" and len(steps) > 1:
                        raise _RefusedError("blocked")
                    if result not in {"reserved", "pending", "confirmed", "aborted"}:
                        raise _RefusedError(result)
                    statuses.add(result)
                if event is None:
                    await _record_evidence(conn, member, request)
                if "pending" in statuses:
                    return "pending"
                return statuses.pop() if len(statuses) == 1 else "review"
        except _RefusedError as refusal:
            # Roll back the entire plan, then burn the original event under
            # the same member lock. Never overwrite an earlier receipt.
            if event is None and refusal.args[0] in (
                "blocked",
                "unchanged",
                "busy",
                "retired",
                "missing",
                "review",
            ):
                await conn.execute(
                    "INSERT INTO grant_request VALUES ($1,$2,$3,$4,NULL,NULL,NULL)",
                    *member,
                    request,
                )
                await conn.execute(
                    """UPDATE grant_member SET refused_count=refused_count+1
                       WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3""",
                    *member,
                )
            return refusal.args[0]


async def _protected_removal(conn, key, action, delta, kind, source_key):
    """Call under member and target locks, including on pending rechecks."""
    # Recalculation has no durable, per-tier retirement witness yet. Removing
    # a captured source would make its earning look unprocessed again.
    if action == "recalculate" and await conn.fetchval(
        """SELECT true FROM grant_earned_crossing WHERE target_id=$1
           AND kind=$2 AND chain_id::text || ':' || threshold_id::text=$3
           AND eligible LIMIT 1""",
        key,
        kind,
        source_key,
    ):
        return True
    if delta != "remove" or action == "revoke":
        return False
    return await conn.fetchval(
        "SELECT EXISTS(SELECT FROM grant_unrepresented_earnings WHERE target_id=$1)",
        key,
    )


async def _step(conn, request, step, decide, *, replay, clock):
    target, revision, change, held, exclusive = step
    row = await _lock(conn, target)
    if row is None:
        return "missing"
    if row["retired"]:
        return "retired"
    key = row["target_id"]
    action, kind, source_key, *times = change
    deadline = times[0] if times else None
    receipt = await conn.fetchrow(
        """SELECT status, expected_revision, action, kind, source_key, exclusive_exit, deadline, discord_delta
           FROM grant_operation WHERE target_id=$1 AND request_id=$2""",
        key,
        request,
    )
    if replay:
        if receipt is None:
            return "review"
        if tuple(receipt)[1:-1] != (
            revision,
            action,
            kind,
            source_key,
            exclusive,
            deadline,
        ):
            return "mismatch"
        if receipt["status"] == "pending" and await _protected_removal(
            conn, key, action, receipt["discord_delta"], kind, source_key
        ):
            return "review"
        return receipt["status"]
    renewing = False
    if action == "expire" or deadline is not None:
        if kind != "timer" or deadline is None:
            return "blocked"
        active = await conn.fetchval(
            """SELECT expires_at FROM grant_source
               WHERE target_id=$1 AND kind='timer' AND source_key=$2""",
            key,
            source_key,
        )
        # The sweep's trusted observation time is separate from the captured expiry.
        if (
            not isinstance(clock, datetime)
            or clock.utcoffset() is None
            or clock < target[2]
        ):
            return "blocked"
        if deadline <= target[2] or (action == "add" and deadline <= clock):
            return "blocked"
        if action == "expire" and (active != deadline or clock < deadline):
            return "blocked"
        if action == "add" and active is not None:
            if active > deadline:
                return "blocked"
            renewing = active < deadline
    current = await conn.fetch(
        "SELECT kind, source_key FROM grant_source WHERE target_id=$1", key
    )
    sources = {(k, v) for k, v in current}
    delta = decide(step, row["revision"], row["revoked"], sources)
    if delta not in {"keep", "remove", "add"} or revision != row["revision"]:
        return "blocked"
    if await _protected_removal(conn, key, action, delta, kind, source_key):
        return "review"
    exists = (kind, source_key) in sources
    if (
        not renewing
        and delta == "keep"
        and (
            (action in {"add", "restore"} and exists and not row["revoked"])
            or (action in {"release", "expire", "recalculate"} and not exists)
            or (action == "revoke" and not sources and row["revoked"])
        )
    ):
        return "unchanged"
    inserted = await conn.fetchval(
        """INSERT INTO grant_operation
           (target_id, request_id, expected_revision, action, kind, source_key, exclusive_exit, discord_delta, deadline)
           VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9) ON CONFLICT DO NOTHING RETURNING true""",
        key,
        request,
        revision,
        action,
        kind,
        source_key,
        exclusive,
        delta,
        deadline,
    )
    return "reserved" if inserted else "busy"


async def _finish(conn, target, request, confirmed, *, producer=None):
    """Use the same member-before-target lock order as reservation."""
    if type(confirmed) is not bool or not conn.is_in_transaction():
        return "blocked"
    if await conn.fetchval("SHOW transaction_isolation") != "read committed":
        return "blocked"
    if not await _lock_member(conn, _membership(target)):
        return "missing"
    if await _needs_review(conn, target[:3]):
        return "review"
    row = await _lock(conn, target)
    if row is None:
        return "missing"
    if row["retired"]:
        return "retired"
    key = row["target_id"]
    if confirmed:
        pending_op = await conn.fetchrow(
            """SELECT action, discord_delta, kind, source_key FROM grant_operation
               WHERE target_id=$1 AND request_id=$2 AND status='pending'""",
            key,
            request,
        )
        if pending_op and await _protected_removal(conn, key, *pending_op):
            return "review"
    status = "confirmed" if confirmed else "aborted"
    operation = await conn.fetchrow(
        """UPDATE grant_operation SET status=$4
           WHERE target_id=$1 AND request_id=$2 AND expected_revision=$3
           AND status='pending' AND producer IS NOT DISTINCT FROM $5::text::jsonb
           RETURNING action, kind, source_key, deadline""",
        key,
        request,
        row["revision"],
        status,
        producer,
    )
    if operation is None:
        return "unchanged"
    action, kind, source, deadline = operation
    if confirmed:
        if action in ("add", "restore"):
            await conn.execute(
                """INSERT INTO grant_source VALUES ($1,$2,$3,$4)
                   ON CONFLICT (target_id, kind, source_key)
                   DO UPDATE SET expires_at=EXCLUDED.expires_at""",
                key,
                kind,
                source,
                deadline,
            )
        elif action in ("release", "recalculate", "expire"):
            await conn.execute(
                "DELETE FROM grant_source WHERE target_id=$1 AND kind=$2 AND source_key=$3",
                key,
                kind,
                source,
            )
        else:
            await conn.execute("DELETE FROM grant_source WHERE target_id=$1", key)
    await conn.execute(
        """UPDATE grant_target SET revision=revision+1, revoked=$2,
               last_revoke=CASE WHEN $3 THEN revision+1 ELSE last_revoke END,
               state_witness=jsonb_build_array(role_id, revision+1, $2::boolean, retired,
                   CASE WHEN $3 THEN revision+1 ELSE last_revoke END),
               source_witness=coalesce(
                   (SELECT snapshot FROM grant_live_sources WHERE target_id=$1),'[]'::jsonb
               )
           WHERE target_id=$1""",
        key,
        action == "revoke" if confirmed else row["revoked"],
        confirmed and action == "revoke",
    )
    await _record_evidence(conn, target[:3], request)
    return status


async def _bind(conn, target, event, identity):
    """Attach the producer in the same transaction that reserved the batch."""
    # Cast canonical JSON text through text on all three paths. The runtime
    # pool would otherwise encode it again, unlike plain asyncpg.
    row = await _lock(conn, target)
    value = await conn.fetchval(
        """UPDATE grant_operation SET producer=$3::text::jsonb
           WHERE target_id=$1 AND request_id=$2 AND status='pending' AND producer IS NULL
           RETURNING discord_delta""",
        row["target_id"],
        event,
        identity,
    )
    if value is None:
        raise RuntimeError("Cannot bind producer")
    return value


async def _matches(conn, target, event, identity, delta):
    row = await _lock(conn, target)
    if row is None:
        return False
    return await conn.fetchval(
        """SELECT producer=$3::text::jsonb AND ($4::text IS NULL OR discord_delta=$4)
           FROM grant_operation WHERE target_id=$1 AND request_id=$2""",
        row["target_id"],
        event,
        identity,
        delta,
    )


async def pending(conn, enrollment, event, steps):
    """Check all pending receipts in the same transaction as settlement."""
    if (
        not conn.is_in_transaction()
        or await conn.fetchval("SHOW transaction_isolation") != "read committed"
    ):
        return False
    if _intake_scope(event, steps) != enrollment or not await _lock_member(
        conn, enrollment
    ):
        return False
    if await _needs_review(conn, enrollment[:3]):
        return False
    roles = await conn.fetchval(
        """SELECT role_ids FROM grant_request WHERE guild_id=$1 AND member_id=$2
           AND joined_at=$3 AND request_id=$4""",
        *enrollment[:3],
        event,
    )
    if roles != [step[0][3] for step in steps]:
        return False
    for step in steps:
        row = await _lock(conn, step[0])
        if row is None or row["revision"] != step[1]:
            return False
        if await _step(conn, event, step, None, replay=True, clock=None) != "pending":
            return False
    return True


def _immutable_batch(steps, identities):
    return (
        type(steps) is tuple
        and 1 <= len(steps) <= 25
        and type(identities) is tuple
        and len(identities) == len(steps)
        and all(type(value) is str and value for value in identities)
        and all(
            type(step) is tuple
            and len(step) == 5
            and type(step[0]) is tuple
            and type(step[2]) is tuple
            for step in steps
        )
    )


async def reserve_batch(conn, event, steps, clock, decide, identities):
    """The producer cannot commit an unbound reservation."""
    if (
        not conn.is_in_transaction()
        or await conn.fetchval("SHOW transaction_isolation") != "read committed"
    ):
        return "blocked"
    if not _immutable_batch(steps, identities):
        return "blocked"
    async with conn.transaction():
        status = await _reserve(conn, event, steps, clock, decide)
        if status in {"pending", "confirmed", "aborted"}:
            for step, identity in zip(steps, identities, strict=True):
                if await _matches(conn, step[0], event, identity, None) is not True:
                    return "mismatch"
        if status != "reserved":
            return status
        values = []
        for step, identity in zip(steps, identities, strict=True):
            values.append(await _bind(conn, step[0], event, identity))
        await _record_evidence(conn, steps[0][0][:3], event)
        return tuple(values)


async def check_batch(conn, enrollment, event, steps, identities, deltas):
    if (
        len(steps) != len(identities)
        or len(steps) != len(deltas)
        or not all(identities)
        or any(d not in {"keep", "add", "remove"} for d in deltas)
    ):
        return False
    if not await pending(conn, enrollment, event, steps):
        return False
    for step, identity, delta in zip(steps, identities, deltas, strict=True):
        if await _matches(conn, step[0], event, identity, delta) is not True:
            return False
    return True


async def finish_batch(conn, enrollment, event, steps, identities, deltas):
    """Never expose single-step settlement to a producer."""
    if (
        not conn.is_in_transaction()
        or not _immutable_batch(steps, identities)
        or type(deltas) is not tuple
    ):
        return False
    steps = tuple(_freeze(step) for step in steps)
    async with conn.transaction():
        if not await check_batch(conn, enrollment, event, steps, identities, deltas):
            return False
        for step, identity in zip(steps, identities, strict=True):
            if (
                await _finish(conn, step[0], event, True, producer=identity)
                != "confirmed"
            ):
                raise RuntimeError("Cannot settle only part of a role change")
        return True


async def active_enrollment(db, guild_id: int, member_id: int):
    """Lookup only. Absence or a new join never creates an enrollment."""
    return await db.fetchrow(
        """SELECT guild_id, member_id, joined_at, enrollment FROM grant_member
           WHERE guild_id=$1 AND member_id=$2""",
        guild_id,
        member_id,
    )


async def menu_scope(conn, enrollment, event):
    """Acquire the member before any producer-specific or role locks."""
    if (
        not conn.is_in_transaction()
        or await conn.fetchval("SHOW transaction_isolation") != "read committed"
    ):
        return "blocked"
    if not await _lock_member(conn, enrollment):
        return "missing"
    member = enrollment[:3]
    if await _needs_review(conn, member):
        return "review"
    if await conn.fetchval(
        """SELECT true FROM grant_request WHERE guild_id=$1 AND member_id=$2
           AND joined_at=$3 AND request_id=$4""",
        *member,
        event,
    ):
        return "known"
    return "busy" if await _pending(conn, member) else "new"


async def menu_options_match(conn, enrollment, expected):
    """Lock the entire option set and compare even unchanged source sets."""
    if not conn.is_in_transaction() or not await _lock_member(conn, enrollment):
        return False
    rows = await conn.fetch(
        """SELECT role_id, revision, revoked, retired, target_id FROM grant_target
           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3 AND role_id=ANY($4::bigint[])
           ORDER BY role_id FOR UPDATE""",
        *enrollment[:3],
        list(expected),
    )
    if len(rows) != len(expected):
        return False
    by_id: dict[int, set[tuple[str, str]]] = {row["target_id"]: set() for row in rows}
    for target_id, kind, key in await conn.fetch(
        "SELECT target_id, kind, source_key FROM grant_source WHERE target_id=ANY($1::bigint[])",
        list(by_id),
    ):
        by_id[target_id].add((kind, key))
    return all(
        not row["retired"]
        and expected[row["role_id"]]
        == (row["revision"], row["revoked"], by_id[row["target_id"]])
        for row in rows
    )


async def seal_menu(conn, enrollment, event):
    """Persist just the replay key for a refused event or unchanged selection."""
    status = await menu_scope(conn, enrollment, event)
    if status not in {"new", "busy"}:
        return False
    await conn.execute(
        """INSERT INTO grant_request (guild_id, member_id, joined_at, request_id, evidence)
           VALUES ($1,$2,$3,$4,NULL)""",
        *enrollment[:3],
        event,
    )
    await conn.execute(
        """UPDATE grant_member SET refused_count=refused_count+1
           WHERE guild_id=$1 AND member_id=$2 AND joined_at=$3""",
        *enrollment[:3],
    )
    return True


async def publication_matches(conn, menu_id: int, expected):
    """Lock the parent before reading options to avoid mixed publication versions."""
    if not conn.is_in_transaction():
        return False
    row = await conn.fetchrow(
        """SELECT guild_id, channel_id, message_id, mode, max_roles, style
           FROM role_menus WHERE menu_id=$1 FOR UPDATE""",
        menu_id,
    )
    if row is None or tuple(row) != expected[:-1]:
        return False
    roles = await conn.fetch(
        """SELECT role_id FROM role_menu_options WHERE menu_id=$1
           ORDER BY position, role_id FOR UPDATE""",
        menu_id,
    )
    return tuple(r["role_id"] for r in roles) == expected[-1]


def _review_id(value):
    return type(value) is int and 0 < value < 2**63


def _review_member(member):
    return (
        type(member) is tuple
        and len(member) == 4
        and _review_id(member[0])
        and _review_id(member[1])
        and type(member[2]) is datetime
        and member[2].tzinfo is timezone.utc
        and member[2].fold == 0
        and isinstance(member[3], UUID)
        and member[3].int != 0
    )


def _review_evidence(value):
    if type(value) is not tuple or len(value) != 4:
        return False
    actor, target, event, reason = value
    return (
        type(target) is tuple
        and len(target) == 5
        and _review_member(_membership(target))
        and _review_id(target[3])
        and isinstance(event, UUID)
        and event.int != 0
        and type(reason) is str
        and (
            (reason == "staff_revoke" and _review_id(actor))
            or (reason == "external_removal" and actor is None)
        )
    )


async def hold_for_review(conn, target, event, *, reason, actor_id, authorized):
    """Stop delivery even during a pending mutation. Never touch Discord.

    Pass an independently authenticated (actor, target, event, reason) from
    trusted intake. External removal requires a verified observation, not an
    inference about who removed the role. True confirms a hold, never removal.
    Commit outside any queued member turn so in-flight work sees the fence.
    """
    evidence = actor_id, target, event, reason
    if (
        not _review_evidence(evidence)
        or not _review_evidence(authorized)
        or authorized != evidence
        or not conn.is_in_transaction()
        or await conn.fetchval("SHOW transaction_isolation") != "read committed"
        or not await _lock_member(conn, _membership(target))
    ):
        return False
    row = await _lock(conn, target)
    if row is None:
        return False
    params = target[4], event, row["target_id"], reason, actor_id
    inserted = await conn.fetchval(
        """INSERT INTO grant_review_hold (enrollment,event,target_id,reason,actor_id)
           VALUES ($1,$2,$3,$4,$5) ON CONFLICT DO NOTHING RETURNING true""",
        *params,
    )
    return bool(
        inserted
        or await conn.fetchval(
            """SELECT true FROM grant_review_hold
           WHERE enrollment=$1 AND event=$2 AND target_id=$3 AND reason=$4
             AND actor_id IS NOT DISTINCT FROM $5""",
            *params,
        )
    )


async def review_holds(conn, captured, *, authenticated_scope, authorized_subject):
    """Private staff preview. Authorize the exact member again before delivery."""
    if (
        not _review_member(captured)
        or type(authenticated_scope) is not tuple
        or len(authenticated_scope) != 2
        or not all(map(_review_id, authenticated_scope))
        or authenticated_scope[0] != captured[0]
        or type(authorized_subject) is not tuple
        or len(authorized_subject) != 2
        or not _review_id(authorized_subject[0])
        or not _review_member(authorized_subject[1])
        or authorized_subject != (authenticated_scope[1], captured)
        or not conn.is_in_transaction()
        or await conn.fetchval("SHOW transaction_isolation") != "read committed"
        or not await _lock_member(conn, captured)
    ):
        return None
    rows = await conn.fetch(
        """SELECT t.role_id,h.reason FROM grant_review_hold h
           JOIN grant_target t USING(target_id)
           WHERE h.enrollment=$1 ORDER BY h.event LIMIT 9""",
        captured[3],
    )
    if not rows:
        return ()
    lines = [
        f"Member {captured[1]} is paused. A role change may already have reached Discord. "
        "Check the exact role IDs and audit log before deciding. Do not retry or undo."
    ]
    reasons = {
        "staff_revoke": "Staff requested revocation. Check that access was removed.",
        "external_removal": "Removal observed. Do not automatically restore access.",
    }
    for role, reason in rows[:8]:
        lines.append(f"Role {role} — {reasons[reason]}")
    if len(rows) > 8:
        lines.append("Additional holds require review.")
    return tuple(lines)


async def latest_earned_receipt(conn, target, event, revision, identity, kind, key):
    """Read only. Do not make a settled crossing loadable for dispatch again."""
    return await conn.fetchval(
        """SELECT true FROM grant_target t
           JOIN grant_earned_crossing c USING(target_id)
           JOIN grant_operation o USING(target_id)
           JOIN grant_source s ON s.target_id=t.target_id AND s.kind=c.kind
             AND s.source_key=o.source_key
           WHERE (t.guild_id,t.member_id,t.joined_at,t.role_id)=($1,$2,$3,$4)
             AND c.enrollment=$5 AND c.event=$6 AND c.revision=$7
             AND c.eligible AND NOT c.review_only
             AND c.captured_in IS DISTINCT FROM pg_current_xact_id_if_assigned()
             AND t.revision-1=c.revision AND NOT t.revoked AND NOT t.retired
             AND o.request_id=c.event AND o.expected_revision=c.revision
             AND o.status='confirmed' AND o.action='add' AND o.kind=c.kind
             AND o.source_key=c.chain_id::text || ':' || c.threshold_id::text
             AND o.discord_delta IN ('add','keep') AND NOT o.exclusive_exit
             AND current_setting('transaction_isolation')='read committed'
             AND c.kind=$9 AND o.source_key=$10 AND o.producer=$8::text::jsonb
             AND o.producer=jsonb_build_array(
                 jsonb_build_array(c.actor_id,'system',c.config_revision,c.enrollment),
                 c.previous_value,c.current_value,c.threshold)
             AND EXISTS (SELECT FROM grant_request r
                 WHERE (r.guild_id,r.member_id,r.joined_at,r.request_id)=($1,$2,$3,$6)
                   AND r.role_ids=ARRAY[t.role_id])""",
        *target,
        event,
        revision,
        identity,
        kind,
        key,
    )

"""Dormant Q-0293 intake inside the trusted progression writer's transaction.

The caller supplies the original, authenticated transition and locked rule.
No Discord I/O here. Dispatch only after commit, with fresh eligibility,
configuration and membership checks. Never reconstruct intake from role lists.
"""

from __future__ import annotations

from uuid import UUID

from services.role_earned_grants import EarnedCrossing
from services.role_grant_policy import Kind, Target
from utils.db import role_grant_enrollment as intake
from utils.db import role_grant_store as store


async def capture(
    conn, crossing: EarnedCrossing, *, correction: bool, exempt: bool
) -> bool:
    """Return true only for the first eligible insert, never on a replay."""
    if (
        not await intake.writable_intake(conn)
        or type(crossing) is not EarnedCrossing
        or type(correction) is not bool
        or type(exempt) is not bool
        or not crossing.crossed()
    ):
        return False
    try:
        crossing.evidence()
    except (ValueError, OverflowError):
        return False
    target = crossing.target
    member = (target.guild_id, target.member_id, target.joined_at)
    if not await store._lock_member(conn, (*member, crossing.enrollment)):
        return False
    row = await store._lock(conn, (*member, target.role_id))
    if row is None:
        # Never silently commit progression without a first-tier witness.
        # Only the enrollment workflow can establish an empty baseline.
        raise RuntimeError("Missing authenticated earned-role target")
    eligible = (
        not correction and not exempt and not row["revoked"] and not row["retired"]
    )
    if eligible and row["revision"] != crossing.revision:
        # Never consume a new tier or rebase a stale award. A previously
        # witnessed tier remains a no-op even if the role has since changed.
        if await intake.witnessed_tier(
            conn,
            crossing.enrollment,
            crossing.kind.value,
            crossing.chain_id,
            crossing.threshold_id,
        ):
            return False
        raise RuntimeError("Stale earned-role target revision")
    review_only = eligible and await store._needs_review(conn, member)
    return (
        bool(
            await intake.insert_crossing(
                conn,
                crossing.event,
                crossing.enrollment,
                row["target_id"],
                crossing.revision,
                crossing.kind.value,
                crossing.chain_id,
                crossing.threshold_id,
                crossing.threshold,
                crossing.previous,
                crossing.current,
                crossing.config_revision,
                crossing.actor_id,
                eligible,
                review_only,
            )
        )
        and not review_only
    )


async def load_crossing(conn, event: UUID) -> EarnedCrossing | None:
    """Read the sealed witness. Do not equate this with current eligibility."""
    if not isinstance(event, UUID) or not event.int:
        return None
    row = await intake.select_crossing(conn, event)
    if row is None:
        return None
    return EarnedCrossing(
        event,
        Target(*row[:4]),
        row["enrollment"],
        row["revision"],
        Kind(row["kind"]),
        *row[7:],
    )

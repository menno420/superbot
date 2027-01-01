"""Temporary role-grant CRUD (reaction-roles overhaul PR 4 — free temp roles).

A ``role_grants`` row (migration 080) records that a member holds a role until
``expires_at``; :mod:`services.role_grants_service` wraps these primitives with
the role mutation + audit, and ``RoleGrantsCog`` sweeps expired rows. Re-granting
the same (guild, member, role) extends the expiry via the unique-key UPSERT.

Co-located with the rest of the role DB layer; accessed as a submodule
(``from utils.db import role_grants``) like ``role_menus``.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime

from utils.db import moderation, pool


async def grant(
    guild_id: int,
    member_id: int,
    role_id: int,
    expires_at: datetime,
    *,
    granted_by: int | None = None,
    observed_at: datetime | None = None,
    replace_before: datetime | None = None,
) -> None:
    """Preserve identity on renewal. Only a fresh assignment after rejoin
    replaces the old row identity, including when both deadlines coincide.
    """
    rows = await pool.fetchall(
        """INSERT INTO role_grants
               (guild_id, member_id, role_id, expires_at, granted_by, created_at)
           VALUES ($1, $2, $3, $4, $5, COALESCE($6::timestamptz, now()))
           ON CONFLICT (guild_id, member_id, role_id)
             DO UPDATE SET expires_at=EXCLUDED.expires_at,
                           granted_by=EXCLUDED.granted_by,
                           grant_id=CASE WHEN role_grants.created_at < $7::timestamptz
                                         THEN EXCLUDED.grant_id ELSE role_grants.grant_id END,
                           created_at=CASE WHEN role_grants.created_at < $7::timestamptz
                                           THEN EXCLUDED.created_at ELSE role_grants.created_at END
             WHERE role_grants.expiry_started_at IS NULL
             RETURNING grant_id""",
        (
            guild_id,
            member_id,
            role_id,
            expires_at,
            granted_by,
            observed_at,
            replace_before,
        ),
    )
    if not rows:
        raise RuntimeError("The previous expiry requires review")


async def begin_expiry(
    guild_id: int,
    grant_id: int,
    member_id: int,
    role_id: int,
    created: datetime,
    deadline: datetime,
) -> bool:
    """Reserve expiry for one dispatch or review only, outside a transaction.

    A crash or lost reply leaves a visible hold. Never expire a hold by age.
    """
    rows = await pool.fetchall(
        """UPDATE role_grants SET expiry_started_at = clock_timestamp()
           WHERE guild_id=$1 AND grant_id=$2 AND member_id=$3 AND role_id=$4
             AND created_at=$5 AND expires_at=$6 AND expiry_started_at IS NULL
           RETURNING grant_id""",
        (guild_id, grant_id, member_id, role_id, created, deadline),
    )
    return bool(rows)


async def list_expired(guild_id: int, now: datetime) -> list[dict]:
    """Expired grants for a guild (the sweep read)."""
    return await pool.fetchall(
        "SELECT grant_id, member_id, role_id, expiry_started_at FROM role_grants "
        "WHERE guild_id=$1 AND expires_at <= $2",
        (guild_id, now),
    )


async def still_expired(
    guild_id: int, grant_id: int, cutoff: datetime, member_id: int, role_id: int
) -> tuple[datetime, datetime] | None:
    """A renewal updates the same id. Recheck under the member turn."""
    rows = await pool.fetchall(
        "SELECT created_at, expires_at FROM role_grants "
        "WHERE guild_id=$1 AND grant_id=$2 AND expires_at <= $3 "
        "AND member_id=$4 AND role_id=$5",
        (guild_id, grant_id, cutoff, member_id, role_id),
    )
    return (rows[0]["created_at"], rows[0]["expires_at"]) if rows else None


async def list_for_member(guild_id: int, member_id: int) -> list[dict]:
    """A member's active temp grants (for a future `!temproles` listing)."""
    return await pool.fetchall(
        "SELECT role_id, expires_at, created_at, expiry_started_at FROM role_grants "
        "WHERE guild_id=$1 AND member_id=$2 ORDER BY expires_at",
        (guild_id, member_id),
    )


async def delete_grant(grant_id: int, deadline: datetime) -> bool:
    """Retire only the expiry observed before Discord I/O."""
    rows = await pool.fetchall(
        "DELETE FROM role_grants WHERE grant_id=$1 AND expires_at=$2 RETURNING grant_id",
        (grant_id, deadline),
    )
    return bool(rows)


async def remove(guild_id: int, member_id: int, role_id: int) -> None:
    """Supersede only ordinary timers. Interrupted expiry needs separate review."""
    await pool.execute(
        "DELETE FROM role_grants WHERE guild_id=$1 AND member_id=$2 AND role_id=$3 "
        "AND expiry_started_at IS NULL",
        (guild_id, member_id, role_id),
    )


async def delete_for_guild(guild_id: int) -> int:
    """Delete every grant for a departed guild (teardown). Returns the count."""
    rows = await pool.fetchall(
        "DELETE FROM role_grants WHERE guild_id=$1 RETURNING grant_id",
        (guild_id,),
    )
    return len(rows)


async def timed_roles(
    guild_id: int, member_id: int | None = None
) -> frozenset[tuple[int, int]]:
    """Pending timers, including overdue ones the sweep can still remove."""
    rows = await pool.fetchall(
        "SELECT member_id, role_id FROM role_grants "
        "WHERE guild_id=$1 AND ($2::bigint IS NULL OR member_id=$2)",
        (guild_id, member_id),
    )
    return frozenset((row["member_id"], row["role_id"]) for row in rows)


# Short-lived review token only. A matching rewrite must invalidate consent.
# Discard every pending review on worker restart or database restore.
_INTERRUPTED_FIELDS = (
    "grant_id, guild_id, member_id, role_id, granted_by, created_at, "
    "expires_at, expiry_started_at, "
    "tableoid::text || ':' || xmin::text || ':' || ctid::text AS revision"
)


async def list_interrupted(guild_id: int, after: int, limit: int) -> list[dict]:
    return await pool.fetchall(
        f"SELECT {_INTERRUPTED_FIELDS} FROM role_grants "
        "WHERE guild_id=$1 AND grant_id>$2 AND expiry_started_at IS NOT NULL "
        "AND expires_at<=now() ORDER BY grant_id LIMIT $3",
        (guild_id, after, limit),
    )


async def retire_interrupted(
    row: dict, actor_id: int, recheck: Callable[[], Awaitable[None]]
) -> bool:
    """Commit a staff decision with its receipt, or neither.

    The caller holds the member turn. Recheck must raise on denial and
    perform bounded reads outside the DB only, after all write lock waits.
    """
    async with pool.transaction() as conn:
        current = await pool.fetchone(
            f"SELECT {_INTERRUPTED_FIELDS} FROM role_grants "
            "WHERE guild_id=$1 AND grant_id=$2 AND expiry_started_at IS NOT NULL "
            "AND expires_at<=now() FOR UPDATE",
            (row["guild_id"], row["grant_id"]),
            conn=conn,
        )
        if current is None or current != row:
            return False
        deleted = await pool.fetchone(
            "DELETE FROM role_grants WHERE guild_id=$1 AND grant_id=$2 "
            "RETURNING grant_id",
            (current["guild_id"], current["grant_id"]),
            conn=conn,
        )
        if deleted is None:
            return False
        # The target is the role. This is not a disciplinary mark on a member.
        await moderation.log_mod_action(
            current["guild_id"],
            "retire_interrupted_timer",
            current["role_id"],
            actor_id,
            f"Closed timer #{current['grant_id']} without changing access. "
            f"Due {current['expires_at'].isoformat()}, expiry check started "
            f"{current['expiry_started_at'].isoformat()}.",
            conn=conn,
        )
        await recheck()
    return True

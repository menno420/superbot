"""Role-threshold and reaction-role table CRUD.

Time-based role thresholds (``days_required``) and XP-based thresholds
(``level_required`` + ``xp_auto_assign``) both live in the same
``role_thresholds`` table; the helpers below target each column set.
Reaction roles are separate but co-located here because the
role_cog/views/roles/* layer is their only consumer.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from utils.db import pool

# ---------------------------------------------------------------------------
# Time-based and XP-based role thresholds
# ---------------------------------------------------------------------------


class ThresholdConflictError(ValueError):
    """The stored role identity differs from the requested one."""


async def get_role_thresholds(guild_id: int) -> list[dict]:
    return await pool.fetchall(
        "SELECT role_name, days_required, level_required, xp_auto_assign, "
        "role_id, display_name "
        "FROM role_thresholds WHERE guild_id=$1 ORDER BY days_required",
        (guild_id,),
    )


_TIER_LOCK = "SELECT pg_advisory_xact_lock(hashtextextended('role_thresholds', $1))"


# Short-lived optimistic PostgreSQL token, never a durable ID. A rewrite or
# new tuple invalidates the preview even if every visible value is unchanged.
# Expire previews with their in-memory view. Never resume after restore/restart.
_REVISION = "tableoid::text || ':' || xmin::text || ':' || ctid::text"


async def get_reviewable_thresholds(guild_id: int) -> list[dict]:
    """Read each rule and the complete guild schedule in one snapshot."""
    rows = await pool.fetchall(
        "SELECT role_name, days_required, level_required, xp_auto_assign, "
        f"role_id, display_name, {_REVISION} AS revision "
        "FROM role_thresholds WHERE guild_id=$1 ORDER BY days_required, role_name",
        (guild_id,),
    )
    # Sibling changes can lift a same-day or same-level hold. Share one
    # immutable snapshot across the in-memory previews, never a public ID.
    schedule = frozenset(row["revision"] for row in rows)
    return [dict(row, schedule_revision=schedule) for row in rows]


async def link_reviewed_threshold(
    guild_id: int,
    role_name: str,
    *,
    days_required: int,
    level_required: int | None,
    xp_auto_assign: bool,
    display_name: str | None,
    reviewed_role_id: int,
    reviewed_role_name: str,
    revision: str,
    schedule_revision: frozenset[str],
    revalidate: Callable[[], Awaitable[None]],
) -> None:
    """Bind one reviewed legacy row without inferring access or granting a role.

    Revalidate live staff and role authority after all lock waits, before
    commit. The callback must raise on denial, perform no mutations and never
    acquire a DB connection. Publish audit and invalidate caches after commit.
    Neither the stored name nor the current name authorizes a link.
    """
    if (
        type(guild_id) is not int
        or not 0 < guild_id < 2**63
        or not isinstance(revision, str)
        or not revision
        or type(reviewed_role_id) is not int
        or not 0 < reviewed_role_id < 2**63
        or reviewed_role_id == guild_id
        or not isinstance(role_name, str)
        or not role_name.strip()
        or not isinstance(reviewed_role_name, str)
        or not reviewed_role_name.strip()
        or type(days_required) is not int
        or days_required < 0
        or type(xp_auto_assign) is not bool
        or (xp_auto_assign and level_required is None)
        or (
            level_required is not None
            and (type(level_required) is not int or level_required < 1)
        )
    ):
        raise ThresholdConflictError("Review the role and both rules before linking.")
    names = {role_name.strip().casefold(), reviewed_role_name.strip().casefold()}
    async with pool.transaction() as conn:
        await conn.execute(_TIER_LOCK, guild_id)
        rows = await pool.fetchall(
            f"SELECT role_name, role_id, display_name, {_REVISION} AS revision "
            "FROM role_thresholds "
            "WHERE guild_id=$1 FOR UPDATE",
            (guild_id,),
            conn=conn,
        )
        if frozenset(row["revision"] for row in rows) != schedule_revision:
            raise ThresholdConflictError(
                "The reward schedule changed. Review Time Roles and XP Roles again."
            )
        for row in rows:
            if row["role_name"] == role_name:
                continue
            if row["role_id"] == reviewed_role_id or any(
                name and name.strip().casefold() in names
                for name in (row["role_name"], row["display_name"])
            ):
                raise ThresholdConflictError(
                    "Another rule uses this role or name. Review Time Roles and XP Roles."
                )
        saved = await pool.fetchone(
            "UPDATE role_thresholds SET role_id=$3 "
            "WHERE guild_id=$1 AND role_name=$2 AND role_id IS NULL "
            "AND days_required=$4 AND level_required IS NOT DISTINCT FROM $5 "
            "AND xp_auto_assign=$6 AND display_name IS NOT DISTINCT FROM $7 "
            f"AND ({_REVISION})=$8 RETURNING role_id",
            (
                guild_id,
                role_name,
                reviewed_role_id,
                days_required,
                level_required,
                xp_auto_assign,
                display_name,
                revision,
            ),
            conn=conn,
        )
        if saved is None:
            raise ThresholdConflictError("Rule changed. Review both tiers again.")
        # No Discord writes. A timeout, cancellation or denial rolls back.
        await asyncio.wait_for(revalidate(), timeout=10)


async def _save_tier(
    query: str, guild_id: int, role_name: str, role_id: int | None, values: tuple
) -> None:
    """Serialize ID lookup + upsert until commit. The primary key is still a name."""
    async with pool.transaction() as conn:
        await conn.execute(_TIER_LOCK, guild_id)
        candidates = await pool.fetchall(
            "SELECT role_id, role_name, days_required, level_required, xp_auto_assign "
            "FROM role_thresholds WHERE guild_id=$1 AND (role_id=$2 OR role_id IS NULL) "
            "FOR UPDATE",
            (guild_id, role_id),
            conn=conn,
        )
        # The time engine resolves legacy names with strip().lower().
        # A second key differing only by case could silently undo this save.
        rows = []
        for row in candidates:
            if row["role_id"] is not None:
                rows.append(row)
            elif role_id is None and row["role_name"] == role_name:
                continue  # The same legacy key can still be edited.
            elif row["role_name"].strip().lower() == role_name.strip().lower() and (
                row["days_required"] > 0
                or (row["level_required"] is None and not row["xp_auto_assign"])
            ):
                raise ThresholdConflictError(
                    "Nothing saved. A name-only time rule matches this role. "
                    "Review it under Time Roles."
                )
            elif row["role_name"] == role_name:
                # A renamed ID below reuses its old key, bypassing ON CONFLICT
                # with a legacy XP rule that still resolves by this exact name.
                raise ThresholdConflictError(
                    "Nothing saved. A name-only XP rule matches this role. "
                    "Review it under XP Roles."
                )
        if len(rows) > 1:
            raise ThresholdConflictError(
                "Nothing saved. Several rules refer to this role. "
                "Check both Time Roles and XP Roles."
            )
        if rows:
            # A rename changes the display snapshot, not the storage key.
            role_name = rows[0]["role_name"]
        saved = await pool.fetchone(query, (guild_id, role_name, *values), conn=conn)
        if saved is None:
            raise ThresholdConflictError(
                "Nothing saved. Check Time Roles and XP Roles. A rule for another "
                "role or a name-only rule may already use that name. A zero-day "
                "rule cannot share a role with an XP rule."
            )


async def set_role_threshold(
    guild_id: int,
    role_name: str,
    days: int,
    *,
    role_id: int | None = None,
    display_name: str | None = None,
) -> None:
    """Upsert the time tier for a role threshold.

    The two tiers share one identity. A name match alone cannot authorize
    rebinding a sibling tier, including a legacy one without an id.
    """
    await _save_tier(
        """INSERT INTO role_thresholds
               (guild_id, role_name, days_required, role_id, display_name)
           VALUES ($1, $2, $3, $4, $5)
           ON CONFLICT (guild_id, role_name) DO UPDATE SET
               days_required = EXCLUDED.days_required,
               display_name = COALESCE(
                   EXCLUDED.display_name, role_thresholds.display_name
               )
           WHERE role_thresholds.role_id IS NOT DISTINCT FROM EXCLUDED.role_id
             AND (EXCLUDED.days_required > 0
                  OR (role_thresholds.level_required IS NULL
                      AND role_thresholds.xp_auto_assign IS NOT TRUE))
           RETURNING role_id""",
        guild_id,
        role_name,
        role_id,
        (days, role_id, display_name),
    )


# The last rule also protects earned access from self-service removal.
# Inspect the bindings visible to the DELETE and roll back the entire edit
# when the role would become removable. A retained time/XP row stays protected.
_DELETED_BINDINGS = """
    RETURNING EXISTS (
        SELECT 1 FROM reaction_roles WHERE guild_id=$1 AND role_id=$3
        UNION ALL
        SELECT 1 FROM role_menu_options o JOIN role_menus m ON m.menu_id=o.menu_id
        WHERE m.guild_id=$1 AND m.message_id IS NOT NULL AND o.role_id=$3
    ) AS still_offered"""


def _check_deleted_rule(deleted: dict | None) -> None:
    if deleted and deleted.get("still_offered"):
        raise ThresholdConflictError(
            "Nothing changed. Removing this rule could let members lose an earned role. "
            "Remove the role from published menus and reaction choices first."
        )


async def remove_role_threshold(
    guild_id: int, role_name: str, *, role_id: int | None
) -> None:
    """Full removal requires the identity seen when the rule was selected."""
    async with pool.transaction() as conn:
        deleted = await pool.fetchone(
            "DELETE FROM role_thresholds WHERE guild_id=$1 AND role_name=$2 "
            "AND role_id IS NOT DISTINCT FROM $3" + _DELETED_BINDINGS,
            (guild_id, role_name, role_id),
            conn=conn,
        )
        if deleted is None:
            raise ThresholdConflictError("Rule changed. Reopen the list and try again.")
        _check_deleted_rule(deleted)


async def _clear_tier(
    query: str,
    guild_id: int,
    role_name: str,
    role_id: int | None,
    *,
    expected_days: int | None = None,
) -> None:
    """Lock the matching row through cleanup, including a legacy NULL id."""
    params = (guild_id, role_name, role_id)
    async with pool.transaction() as conn:
        checked = params if expected_days is None else (*params, expected_days)
        if await pool.fetchone(query, checked, conn=conn) is None:
            raise ThresholdConflictError("Rule changed. Reopen the list and try again.")
        deleted = await pool.fetchone(
            "DELETE FROM role_thresholds "
            "WHERE guild_id=$1 AND role_name=$2 "
            "AND role_id IS NOT DISTINCT FROM $3 "
            "AND days_required=0 AND level_required IS NULL AND xp_auto_assign IS NOT TRUE"
            + _DELETED_BINDINGS,
            params,
            conn=conn,
        )
        _check_deleted_rule(deleted)


async def clear_role_time_threshold(
    guild_id: int,
    role_name: str,
    *,
    role_id: int | None,
    expected_days: int | None = None,
) -> None:
    """Clear only days, preserving the selected role's XP automation."""
    await _clear_tier(
        "UPDATE role_thresholds SET days_required=0 WHERE guild_id=$1 AND role_name=$2 "
        "AND (days_required > 0 OR (level_required IS NULL AND xp_auto_assign IS NOT TRUE)) "
        "AND role_id IS NOT DISTINCT FROM $3 "
        + ("AND days_required=$4 " if expected_days is not None else "")
        + "RETURNING role_id",
        guild_id,
        role_name,
        role_id,
        expected_days=expected_days,
    )


async def clear_role_xp_threshold(
    guild_id: int, role_name: str, *, role_id: int | None
) -> None:
    """Clear only XP, preserving the selected role's time automation."""
    await _clear_tier(
        "UPDATE role_thresholds SET level_required=NULL, xp_auto_assign=FALSE "
        "WHERE guild_id=$1 AND role_name=$2 AND level_required IS NOT NULL "
        "AND role_id IS NOT DISTINCT FROM $3 RETURNING role_id",
        guild_id,
        role_name,
        role_id,
    )


async def get_xp_threshold_roles(guild_id: int) -> list[dict]:
    """Rows with xp_auto_assign=TRUE and a configured level_required."""
    return await pool.fetchall(
        "SELECT role_name, level_required, role_id, display_name "
        "FROM role_thresholds "
        "WHERE guild_id=$1 AND xp_auto_assign=TRUE AND level_required IS NOT NULL "
        "ORDER BY level_required",
        (guild_id,),
    )


async def set_role_xp_threshold(
    guild_id: int,
    role_name: str,
    level_required: int | None,
    auto_assign: bool,
    *,
    role_id: int | None = None,
    display_name: str | None = None,
) -> None:
    """Upsert the XP automation columns for a role threshold row.

    If no row exists for (guild_id, role_name), inserts one with
    days_required=0.  Only updates the XP columns; existing
    days_required is preserved on conflict. As for time writes, the stored
    identity must match, including NULL for name-only rules.
    """
    await _save_tier(
        """INSERT INTO role_thresholds
               (guild_id, role_name, days_required, level_required, xp_auto_assign,
                role_id, display_name)
           VALUES ($1, $2, 0, $3, $4, $5, $6)
           ON CONFLICT (guild_id, role_name) DO UPDATE SET
               level_required = EXCLUDED.level_required,
               xp_auto_assign = EXCLUDED.xp_auto_assign,
               display_name = COALESCE(
                   EXCLUDED.display_name, role_thresholds.display_name
               )
           WHERE role_thresholds.role_id IS NOT DISTINCT FROM EXCLUDED.role_id
             AND (role_thresholds.days_required > 0
                  OR role_thresholds.level_required IS NOT NULL
                  OR role_thresholds.xp_auto_assign IS TRUE)
           RETURNING role_id""",
        guild_id,
        role_name,
        role_id,
        (level_required, auto_assign, role_id, display_name),
    )


# ---------------------------------------------------------------------------
# Role-automation exemptions (per-role, id-keyed) — migration 052
# ---------------------------------------------------------------------------


async def get_role_exemptions(guild_id: int) -> list[dict]:
    """Return every exemption row for ``guild_id`` (role_id + both flags)."""
    return await pool.fetchall(
        "SELECT role_id, exempt_xp, exempt_time "
        "FROM role_automation_exemptions WHERE guild_id=$1 ORDER BY role_id",
        (guild_id,),
    )


async def set_role_exemption(
    guild_id: int,
    role_id: int,
    *,
    exempt_xp: bool,
    exempt_time: bool,
) -> None:
    """Upsert the exemption flags for a single role."""
    await pool.execute(
        """INSERT INTO role_automation_exemptions
               (guild_id, role_id, exempt_xp, exempt_time)
           VALUES ($1, $2, $3, $4)
           ON CONFLICT (guild_id, role_id) DO UPDATE SET
               exempt_xp = EXCLUDED.exempt_xp,
               exempt_time = EXCLUDED.exempt_time""",
        (guild_id, role_id, exempt_xp, exempt_time),
    )


async def clear_role_exemption(guild_id: int, role_id: int) -> None:
    """Delete the exemption row for a role (used when both flags clear)."""
    await pool.execute(
        "DELETE FROM role_automation_exemptions WHERE guild_id=$1 AND role_id=$2",
        (guild_id, role_id),
    )


# ---------------------------------------------------------------------------
# Reaction roles
# ---------------------------------------------------------------------------


async def add_reaction_role(
    guild_id: int,
    message_id: int,
    emoji: str,
    role_id: int,
) -> None:
    await pool.execute(
        """INSERT INTO reaction_roles (guild_id, message_id, emoji, role_id)
           VALUES ($1, $2, $3, $4)
           ON CONFLICT (guild_id, message_id, emoji)
             DO UPDATE SET role_id=EXCLUDED.role_id""",
        (guild_id, message_id, emoji, role_id),
    )


async def remove_reaction_role(
    guild_id: int, message_id: int, emoji: str, expected_role_id: int
) -> bool:
    """Compare and remove in one statement, even across concurrent rebindings."""
    row = await pool.fetchone(
        "DELETE FROM reaction_roles WHERE guild_id=$1 AND message_id=$2 "
        "AND emoji=$3 AND role_id=$4 RETURNING role_id",
        (guild_id, message_id, emoji, expected_role_id),
    )
    return row is not None


async def get_reaction_role(
    guild_id: int,
    message_id: int,
    emoji: str,
) -> int | None:
    row = await pool.fetchone(
        "SELECT role_id FROM reaction_roles "
        "WHERE guild_id=$1 AND message_id=$2 AND emoji=$3",
        (guild_id, message_id, emoji),
    )
    return row["role_id"] if row else None


async def get_all_reaction_roles(guild_id: int) -> list[dict]:
    return await pool.fetchall(
        "SELECT message_id, emoji, role_id FROM reaction_roles WHERE guild_id=$1",
        (guild_id,),
    )


async def get_reaction_roles_for_message(
    guild_id: int,
    message_id: int,
) -> list[dict]:
    """Every emoji → role binding on one message (the unique-mode sibling read)."""
    return await pool.fetchall(
        "SELECT emoji, role_id FROM reaction_roles WHERE guild_id=$1 AND message_id=$2",
        (guild_id, message_id),
    )


# ---------------------------------------------------------------------------
# Per-message reaction modes (overhaul PR 3 — Carl's `rr <mode> <msg_id>`)
# ---------------------------------------------------------------------------
# Mode is a property of the *message*, not a single emoji binding. No row ⇒
# 'normal', so existing reaction messages behave exactly as before.


async def set_reaction_message_mode(
    guild_id: int,
    message_id: int,
    mode: str,
) -> None:
    """Set (or change) a reaction-role message's mode (normal/unique/verify)."""
    await pool.execute(
        """INSERT INTO reaction_role_message_modes (guild_id, message_id, mode)
           VALUES ($1, $2, $3)
           ON CONFLICT (guild_id, message_id) DO UPDATE SET mode=EXCLUDED.mode""",
        (guild_id, message_id, mode),
    )


async def get_reaction_message_mode(guild_id: int, message_id: int) -> str:
    """Return a message's reaction mode, defaulting to ``'normal'`` (no row)."""
    row = await pool.fetchone(
        "SELECT mode FROM reaction_role_message_modes "
        "WHERE guild_id=$1 AND message_id=$2",
        (guild_id, message_id),
    )
    return row["mode"] if row else "normal"


async def clear_reaction_message_mode(guild_id: int, message_id: int) -> None:
    """Reset a message back to the default ``'normal'`` mode (drop its row)."""
    await pool.execute(
        "DELETE FROM reaction_role_message_modes WHERE guild_id=$1 AND message_id=$2",
        (guild_id, message_id),
    )


async def get_reaction_message_modes(guild_id: int) -> list[dict]:
    """All non-default message modes in a guild (the panel's mode display)."""
    return await pool.fetchall(
        "SELECT message_id, mode FROM reaction_role_message_modes WHERE guild_id=$1",
        (guild_id,),
    )


async def delete_reaction_modes_for_guild(guild_id: int) -> int:
    """Drop every reaction-message mode row for a departed guild (teardown)."""
    rows = await pool.fetchall(
        "DELETE FROM reaction_role_message_modes WHERE guild_id=$1 RETURNING message_id",
        (guild_id,),
    )
    return len(rows)


async def delete_role_thresholds_for_guild(guild_id: int) -> int:
    """Drop every ``role_thresholds`` row for a departed guild (teardown)."""
    rows = await pool.fetchall(
        "DELETE FROM role_thresholds WHERE guild_id=$1 RETURNING role_name",
        (guild_id,),
    )
    return len(rows)


async def delete_role_exemptions_for_guild(guild_id: int) -> int:
    """Drop every ``role_automation_exemptions`` row for a departed guild (teardown)."""
    rows = await pool.fetchall(
        "DELETE FROM role_automation_exemptions WHERE guild_id=$1 RETURNING role_id",
        (guild_id,),
    )
    return len(rows)


async def delete_reaction_roles_for_guild(guild_id: int) -> int:
    """Drop every ``reaction_roles`` row for a departed guild (teardown).

    ``reaction_roles`` is guild-scoped (PK ``guild_id, message_id, emoji``) and
    does NOT self-clean on message delete — no message-delete handler removes its
    rows — so guild-leave needs an explicit purge.
    """
    rows = await pool.fetchall(
        "DELETE FROM reaction_roles WHERE guild_id=$1 RETURNING message_id",
        (guild_id,),
    )
    return len(rows)

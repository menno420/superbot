"""Shared XP level-role planning.

The rule that turns "member is now level N" into a concrete role add/remove
set — the configured threshold list, stacking vs. single-role mode, and the
XP-exempt roles — lived inline in ``cogs/xp/listener``.  It is now one pure
planner shared by:

* the **live** level-up path (``cogs.xp.listener._apply_xp_threshold_roles``),
* the **bot-to-bot migration** (``services.xp_migration``), so an imported
  member is granted exactly the level roles they would have earned live.

Keeping one planner is the point: two copies of the stack/exempt logic would
drift.  The planner remains pure (no DB, no ``await``) — the caller fetches the
guild's threshold list / stack flag / exempt set once and passes them in, so a
batch import can plan every member off a single set of reads and apply them in
one :func:`services.role_automation.apply` call.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from core.runtime import resources
from services.role_automation import Assignment
from utils import db
from utils.db import role_grants
from utils.guild_config_accessors import get_xp_threshold_roles
from utils.member_turns import one_at_a_time

logger = logging.getLogger(__name__)


def plan_level_role_assignments(
    guild: Any,
    member: Any,
    new_level: int,
    *,
    stack: bool,
    exempt_xp_ids: frozenset[int],
    xp_roles: list[dict],
    reason: str,
    timed: frozenset[tuple[int, int]] = frozenset(),
) -> list[Assignment]:
    """Return the role assignments that bring *member* to *new_level*.

    Returns ``[]`` when the member holds an XP-exempt role, when nothing is
    configured/resolvable, or when the member already holds the correct roles.

    * **Stacking mode** — one promote assignment per newly-earned role
      (``level_required <= new_level``) the member does not already hold.
    * **Single-role mode** — keep only the highest earned tier: one assignment
      carrying the promote to the top qualifying role plus demotions of every
      other configured tier the member currently holds.

    A stored ID survives a rename, never a deletion. Only legacy rows
    without an ID may use an unambiguous exact name.
    """
    member_role_ids = {r.id for r in getattr(member, "roles", ())}
    if member_role_ids & exempt_xp_ids:
        return []

    qualifying: list = []  # earned roles (level_required <= new_level)
    configured: list = []  # every configured XP role that resolves
    for role_cfg in xp_roles:
        role_id = role_cfg.get("role_id")
        if role_id is None:
            name = role_cfg["role_name"]
            if sum(role.name == name for role in guild.roles) > 1:
                continue
            discord_role = resources.resolve_role(guild, name=name)
        else:
            discord_role = resources.resolve_role(guild, role_id=role_id)
        if discord_role is None:
            continue
        configured.append(discord_role)
        if role_cfg["level_required"] <= new_level:
            qualifying.append(discord_role)
    if not qualifying:
        return []

    # A timed assignment is not a permanent reward and remains under
    # the sweep's control until an earned grant succeeds.
    member_roles = [r for r in member.roles if (member.id, r.id) not in timed]
    member_display = getattr(member, "display_name", str(getattr(member, "id", "?")))
    assignments: list[Assignment] = []

    if stack:
        for r in (role for role in qualifying if role not in member_roles):
            assignments.append(
                Assignment(
                    member_id=member.id,
                    member_display=member_display,
                    add_role_id=r.id,
                    add_role_name=r.name,
                    remove_role_ids=(),
                    remove_role_names=(),
                    reason=reason,
                    days_in_guild=0,
                    joined_at=getattr(member, "joined_at", None),
                ),
            )
    else:
        # Single-role mode: keep only the highest earned level role
        # (xp_roles is ordered by level_required ascending).
        target = qualifying[-1]
        add = None if target in member_roles else target
        to_remove = [r for r in configured if r != target and r in member_roles]
        if add is not None or to_remove:
            assignments.append(
                Assignment(
                    member_id=member.id,
                    member_display=member_display,
                    add_role_id=add.id if add is not None else None,
                    keep_role_id=target.id if to_remove else None,
                    add_role_name=add.name if add is not None else None,
                    remove_role_ids=tuple(r.id for r in to_remove),
                    remove_role_names=tuple(r.name for r in to_remove),
                    reason=reason,
                    days_in_guild=0,
                    joined_at=getattr(member, "joined_at", None),
                ),
            )

    return assignments


@one_at_a_time
async def sync_level_roles(
    guild_id: int,
    user_id: int,
    guild: Any,
    new_level: int,
    *,
    client: Any,
    joined: datetime | None,
    work: bool = False,
    previous_level: int | None = None,
) -> None:
    """Plan and apply inside the same turn as expiry and manual picks."""
    try:
        from services import role_automation, role_exemption_service
        from services.role_automation import summarize_failures

        # Capture the triggering join before any announcement, subscriber or
        # member turn. Two missing join times never prove the same membership.
        if not isinstance(joined, datetime) or joined.utcoffset() is None:
            return
        if work and (
            type(previous_level) is not int or not 0 <= previous_level < new_level
        ):
            return
        if guild.id != guild_id or client.get_guild(guild_id) is not guild:
            return
        xp_roles = (
            await db.get_xp_threshold_roles(guild_id)
            if work
            else await get_xp_threshold_roles(guild_id)
        )
        floor = previous_level if work and previous_level is not None else -1
        crossed = {
            row.get("role_id")
            for row in xp_roles
            if floor < row["level_required"] <= new_level
        }
        if not crossed:
            return

        member = await guild.fetch_member(user_id)
        if work and await db.get_xp_threshold_roles(guild_id) != xp_roles:
            return
        exempt = await role_exemption_service.get_exempt_role_ids(guild_id)
        stack = await role_exemption_service.xp_roles_stack(guild_id)
        timed = await role_grants.timed_roles(guild_id, user_id)
        if (await db.get_xp(user_id, guild_id))["level"] != new_level:
            return
        if client.get_guild(guild_id) is not guild:
            return
        for witness in (member, resources.resolve_member(guild, user_id)):
            if (
                witness is None
                or witness.guild is not guild
                or witness.id != user_id
                or witness.joined_at != joined
            ):
                return

        # No name-only fallback for live grants. A missing higher tier must
        # never cause a single-tier plan to select or remove the wrong role.
        verified = [
            row
            for row in xp_roles
            if type(row.get("role_id")) is int
            and getattr(
                resources.resolve_role(guild, role_id=row["role_id"]), "id", None
            )
            == row["role_id"]
        ]
        if len(verified) != len(xp_roles):
            logger.warning(
                "XP roles require staff review of missing role IDs for guild %d",
                guild_id,
            )
            if not stack:
                return
            xp_roles = verified

        assignments = plan_level_role_assignments(
            guild,
            member,
            new_level,
            stack=stack,
            exempt_xp_ids=exempt.xp,
            xp_roles=xp_roles,
            timed=timed,
            reason=f"XP level-up: reached level {new_level}",
        )
        if work:
            assignments = [plan for plan in assignments if plan.add_role_id in crossed]
        if not assignments:
            return

        if work and any(
            plan.remove_role_ids or (user_id, plan.add_role_id) in timed
            for plan in assignments
        ):
            # Discord presence cannot identify which source owns an old tier.
            logger.warning("Work XP roles need ownership review for guild %d", guild_id)
            return
        member_display = getattr(member, "display_name", str(member.id))
        result = await role_automation.apply(guild, assignments, actor_type="system")
        if result.succeeded:
            logger.info(
                "XP roles applied for %s (level %d): %d change(s)",
                member_display,
                new_level,
                result.succeeded,
            )
        if result.failed:
            logger.warning(
                "XP role application had %d failure(s) for %s: %s",
                result.failed,
                member_display,
                summarize_failures(result),
            )
    except Exception:
        logger.error(
            "XP role assignment check failed for guild %d",
            guild_id,
            exc_info=True,
        )

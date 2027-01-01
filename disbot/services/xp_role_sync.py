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
from collections import Counter
from datetime import datetime
from typing import Any

from core.runtime import resources
from services.role_automation import Assignment, XpRoleDispatch
from utils import db
from utils.db import role_grants
from utils.guild_config_accessors import get_xp_threshold_roles
from utils.member_turns import one_at_a_time

logger = logging.getLogger(__name__)


def _verified_rows(guild: Any, rows: list[dict]) -> list[tuple[dict, Any]]:
    """Only exact, unambiguous XP links can be changed by live or imported XP."""
    counts = Counter(
        row["role_id"]
        for row in rows
        if isinstance(row, dict) and type(row.get("role_id")) is int
    )
    verified = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        role_id = row.get("role_id")
        level = row.get("level_required")
        if (
            type(role_id) is not int
            or not 0 < role_id < 2**63
            or role_id == guild.id
            or counts[role_id] != 1
            or type(level) is not int
            or level <= 0
        ):
            continue
        role = resources.resolve_role(guild, role_id=role_id)
        if role is not None and role.id == role_id:
            verified.append((row, role))
    return verified


def _single_winner_id(rows: list[dict], level: int) -> int | None:
    """Rank configured milestones before resolving roles to avoid a lower fallback."""
    if any(
        not isinstance(row, dict)
        or type(row.get("level_required")) is not int
        or row["level_required"] <= 0
        for row in rows
    ):
        return None
    due = [row for row in rows if row["level_required"] <= level]
    if not due:
        return None
    highest = max(row["level_required"] for row in due)
    winners = [row.get("role_id") for row in due if row["level_required"] == highest]
    if len(winners) != 1 or type(winners[0]) is not int:
        return None
    winner = winners[0]
    if sum(row.get("role_id") == winner for row in rows) != 1:
        return None
    return winner


def schedule_snapshot(rows: list[dict]) -> tuple[str, ...]:
    """Bind the full schedule, including duplicate rows, without relying on SQL tie order."""
    import json

    return tuple(
        sorted(json.dumps(row, sort_keys=True, allow_nan=False) for row in rows)
    )


def _superseded(rows: list[dict], level: int, current: int) -> bool:
    return any(
        isinstance(row, dict)
        and type(row.get("level_required")) is int
        and level < row["level_required"] <= current
        for row in rows
    )


async def dispatch_current(guild_id: int, plan: Assignment) -> bool:
    """Recheck the original configuration after timer, member-turn and Discord waits."""
    from services import role_exemption_service

    expected = plan.xp_dispatch
    if expected is None:
        return False
    if await role_exemption_service.xp_roles_stack(guild_id) is not expected.stack:
        return False
    exempt = await role_exemption_service.get_exempt_role_ids(guild_id)
    if exempt.xp != plan.exempt_ids:
        return False
    level = (await db.get_xp(plan.member_id, guild_id))["level"]
    if type(level) is not int or level < expected.level:
        return False
    # Deliberately bypass the chat cache at the mutation boundary.
    rows = await db.get_xp_threshold_roles(guild_id)
    if schedule_snapshot(rows) != expected.schedule:
        return False
    return level == expected.level or (
        expected.crossing
        and not plan.remove_role_ids
        and (expected.stack or not _superseded(rows, expected.level, level))
    )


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
    xp_dispatch: XpRoleDispatch | None = None,
) -> list[Assignment]:
    """Return the role assignments that bring *member* to *new_level*.

    Returns ``[]`` when the member holds an XP-exempt role, when nothing is
    configured/resolvable, or when the member already holds the correct roles.

    * **Stacking mode** — one promote assignment per newly-earned role
      (``level_required <= new_level``) the member does not already hold.
    * **Single-role mode** — keep only the highest earned tier: one assignment
      carrying the promote to the top qualifying role plus demotions of every
      other configured tier the member currently holds.

    A stored ID survives a rename, never a deletion. Missing IDs require
    explicit review even when the displayed name has a single match.
    """
    member_role_ids = {r.id for r in getattr(member, "roles", ())}
    if member_role_ids & exempt_xp_ids:
        return []

    if xp_dispatch is None:
        # Imports supply the entire rule set and the final committed level.
        xp_dispatch = XpRoleDispatch(schedule_snapshot(xp_roles), new_level, stack)
    winner = None if stack else _single_winner_id(xp_roles, new_level)
    if not stack and winner is None:
        return []
    qualifying: list = []  # earned roles (level_required <= new_level)
    configured: list = []  # every configured XP role that resolves
    for role_cfg, discord_role in _verified_rows(guild, xp_roles):
        role_id = role_cfg["role_id"]
        configured.append(discord_role)
        if role_cfg["level_required"] <= new_level and (stack or role_id == winner):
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
                    timed_target=(member.id, r.id) in timed,
                    add_role_name=r.name,
                    remove_role_ids=(),
                    remove_role_names=(),
                    reason=reason,
                    days_in_guild=0,
                    exempt_ids=exempt_xp_ids,
                    xp_dispatch=xp_dispatch,
                    joined_at=getattr(member, "joined_at", None),
                ),
            )
    else:
        # Single-role mode: keep only the highest earned level role
        # (xp_roles is ordered by level_required ascending).
        target = qualifying[-1]
        add = None if target in member_roles else target
        to_remove = [r for r in configured if r != target and r in member_roles]
        if len(configured) != len(xp_roles):
            to_remove = []
        if add is not None or to_remove:
            assignments.append(
                Assignment(
                    member_id=member.id,
                    member_display=member_display,
                    add_role_id=add.id if add is not None else None,
                    timed_target=(member.id, target.id) in timed,
                    keep_role_id=target.id if to_remove else None,
                    add_role_name=add.name if add is not None else None,
                    remove_role_ids=tuple(r.id for r in to_remove),
                    remove_role_names=tuple(r.name for r in to_remove),
                    reason=reason,
                    days_in_guild=0,
                    exempt_ids=exempt_xp_ids,
                    xp_dispatch=xp_dispatch,
                    joined_at=getattr(member, "joined_at", None),
                ),
            )

    return assignments


def _live_tiers(
    guild: Any,
    rows: list[dict],
    new_level: int,
    previous_level: int | None,
    *,
    stack: bool,
) -> list[dict]:
    """Isolate damaged rules. Never fill a missing tier from a name or old level."""
    verified = [row for row, _ in _verified_rows(guild, rows)]
    if len(verified) != len(rows):
        logger.warning(
            "Skipped %d XP rules for guild %d. Check missing or duplicate role IDs and levels.",
            len(rows) - len(verified),
            guild.id,
        )
    # Older chat callbacks lack a before value. In a damaged configuration
    # only the triggering level is certain. Never promote a lower substitute.
    floor = previous_level
    if floor is None:
        floor = 0 if stack and len(verified) == len(rows) else new_level - 1
    crossed = [r for r in verified if floor < r["level_required"] <= new_level]
    if stack or not crossed:
        return crossed
    # A legacy held tier has no ownership proof. Giving the shared planner
    # only the highest new tier prevents it from scheduling any demotions.
    highest = max(r["level_required"] for r in crossed)
    winners = [r for r in crossed if r["level_required"] == highest]
    if len(winners) != 1 or winners[0]["role_id"] != _single_winner_id(rows, new_level):
        logger.warning(
            "Cannot confirm the highest XP role through level %d in guild %d. Check the rules.",
            new_level,
            guild.id,
        )
        return []
    return winners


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
        if (work or previous_level is not None) and (
            type(previous_level) is not int or not 0 <= previous_level < new_level
        ):
            return
        if guild.id != guild_id or client.get_guild(guild_id) is not guild:
            return
        read_rules = db.get_xp_threshold_roles if work else get_xp_threshold_roles
        rows = await read_rules(guild_id)
        if not rows:
            return
        xp_roles = [dict(row) if isinstance(row, dict) else row for row in rows]
        member = await guild.fetch_member(user_id)
        exempt = await role_exemption_service.get_exempt_role_ids(guild_id)
        stack = await role_exemption_service.xp_roles_stack(guild_id)
        timed = await role_grants.timed_roles(guild_id, user_id)
        current_level = (await db.get_xp(user_id, guild_id))["level"]
        # Later XP can commit before this callback. Keep only the original
        # crossing. In single mode yield if a higher configured tier supersedes it.
        if type(current_level) is not int or current_level < new_level:
            return
        if current_level > new_level:
            if previous_level is None:
                return
            if not stack and _superseded(xp_roles, new_level, current_level):
                return
        expected = XpRoleDispatch(
            schedule_snapshot(xp_roles),
            new_level,
            stack,
            crossing=previous_level is not None,
        )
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

        xp_roles = _live_tiers(guild, xp_roles, new_level, previous_level, stack=stack)
        if not xp_roles:
            return

        assignments = plan_level_role_assignments(
            guild,
            member,
            new_level,
            stack=stack,
            exempt_xp_ids=exempt.xp,
            xp_roles=xp_roles,
            timed=timed,
            xp_dispatch=expected,
            reason=f"XP level-up: reached level {new_level}",
        )
        # A legacy timer may predate a rejoin. Neither producer can
        # safely retire that evidence from a member/role pair alone.
        current_timers: set[int] = set()
        if any((user_id, p.add_role_id) in timed for p in assignments):
            current_timers = await role_automation.current_timer_ids(
                guild_id, user_id, joined
            )
        safe = [
            p
            for p in assignments
            if (user_id, p.add_role_id) not in timed or p.add_role_id in current_timers
        ]
        if len(safe) != len(assignments):
            logger.warning("XP timers need ownership review for guild %d", guild_id)
        assignments = safe
        if not assignments:
            return

        if schedule_snapshot(await read_rules(guild_id)) != expected.schedule:
            return
        if client.get_guild(guild_id) is not guild:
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

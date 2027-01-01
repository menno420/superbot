"""Role-automation decision logic — Phase 9h / Track 7 PR 20.

Pure-read decision module extracted from :mod:`disbot.cogs.role_cog`.
Owns the time-based / threshold-based role progression logic:

* :func:`compute_assignments` — pure: given the guild's threshold
  table + the live member roster, return the planned add / remove
  operations.
* :func:`explain_assignment_for` — single-member reasoning for the
  ``!roles explain`` operator surface and the wizard's
  drill-down view.
* :func:`check_preflight` — owner-facing safety check: confirms the
  bot has ``manage_roles`` and that the configured progression
  roles are below the bot's top role.
* :func:`apply` — perform the actual ``add_roles`` /
  ``remove_roles`` calls. Wrapped per-member in try/except so one
  hierarchy-blocked role does not abort the whole batch. Emits
  ``audit.action_recorded`` via the Track 1 shared helper for
  every successful change.

Tests pin:

* Dry-run produces no mutations.
* ``explain_assignment_for`` returns deterministic reasoning.
* Hierarchy preflight catches a progression role above the bot's
  top role.
* Permission preflight catches a missing ``manage_roles``.
"""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import discord

from core.runtime import resources
from services.audit_events import emit_audit_action
from utils.member_turns import one_at_a_time
from utils.role_feasibility import (
    ABOVE_BOT,
    BOT_MISSING_MANAGE_ROLES,
    EVERYONE,
    MANAGED,
    evaluate_role,
)

logger = logging.getLogger("bot.services.role_automation")


# ---------------------------------------------------------------------------
# Data shapes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RoleThreshold:
    """One progression row: ``role_name`` requires ``days_required``.

    ``role_id`` (PR6 id-groundwork, migration 056) lets the engine resolve the
    tier id-first so a role rename never silently orphans it; ``None`` for legacy
    name-only rows, which fall back to normalized-name resolution.
    """

    role_name: str
    days_required: int
    role_id: int | None = None
    # The same role is also an XP (level) reward.  Time reconciliation may
    # *grant* it at ``days_required`` but must never *remove* it from a member
    # who hasn't reached the day count — they may have earned it by level.
    also_xp_reward: bool = False


def is_xp_reward(row: dict) -> bool:
    """The row is a level reward, switched on or paused."""
    return bool(row.get("xp_auto_assign")) or row.get("level_required") is not None


def is_time_tier(row: dict) -> bool:
    """The row is given for days in the server — one source of truth.

    XP-only rows share the table and store ``days_required=0``. The Time Roles
    panel, Role Diagnostics and the engine all ask here, so a role can't be
    listed at "0 days" in one place and be missing from another.
    """
    days = row.get("days_required")
    if days is None:
        return False
    return int(days) > 0 or not is_xp_reward(row)


async def stored_threshold(guild_id: int, role: Any) -> dict:
    """The role's saved time/level rule, or ``{}`` — what an edit form opens on."""
    from utils.db import roles as roles_db

    legacy: dict = {}
    for row in await roles_db.get_role_thresholds(guild_id):
        if row.get("role_id") == role.id:
            return row
        if row.get("role_id") is None and row["role_name"] == role.name:
            legacy = row
    return legacy


def time_thresholds_from_rows(
    rows: list[dict] | tuple[dict, ...],
) -> tuple[
    RoleThreshold,
    ...,
]:
    """The time-based tiers in ``role_thresholds`` rows (:func:`is_time_tier`).

    A row that is an XP
    reward *and* has a real day count (e.g. "Regular at level 10 or 30 days")
    is a time tier flagged ``also_xp_reward``: before 2026-12-21 every
    ``xp_auto_assign`` row was dropped here, so that role's day rule was shown
    in Time Roles but never applied (re-test finding #7).
    """
    out: list[RoleThreshold] = []
    for row in rows:
        if not is_time_tier(row):
            continue
        out.append(
            RoleThreshold(
                role_name=row["role_name"],
                days_required=int(row["days_required"]),
                role_id=row.get("role_id"),
                also_xp_reward=is_xp_reward(row),
            ),
        )
    return tuple(out)


def linked_time_tiers(tiers: tuple[RoleThreshold, ...]) -> tuple[RoleThreshold, ...]:
    """Keep legacy labels visible for repair, never use them as live targets."""
    return tuple(
        tier for tier in tiers if type(tier.role_id) is int and tier.role_id > 0
    )


@dataclass(frozen=True)
class XpRoleDispatch:
    """Full enabled XP schedule and member level seen before planning."""

    schedule: tuple[str, ...]
    level: int
    stack: bool
    crossing: bool = False


@dataclass(frozen=True)
class Assignment:
    """One planned (member, add/remove) operation."""

    member_id: int
    member_display: str
    add_role_id: int | None
    add_role_name: str | None
    remove_role_ids: tuple[int, ...]
    remove_role_names: tuple[str, ...]
    reason: str  # human-readable explanation
    days_in_guild: int
    joined_at: datetime | None = None
    # Cleanup may depend on a higher tier already held when planning.
    keep_role_id: int | None = None
    exempt_ids: frozenset[int] = frozenset()
    timed_target: bool = False
    time_schedule: tuple[RoleThreshold, ...] | None = None
    xp_dispatch: XpRoleDispatch | None = None


@dataclass(frozen=True)
class PreflightResult:
    """Outcome of :func:`check_preflight`."""

    bot_has_manage_roles: bool
    hierarchy_blockers: tuple[str, ...] = ()
    missing_roles: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return (
            self.bot_has_manage_roles
            and not self.hierarchy_blockers
            and not self.missing_roles
        )


# Reason codes for a classified per-member failure.  The manageability codes
# (BOT_MISSING_MANAGE_ROLES / ABOVE_BOT / MANAGED / EVERYONE) come from
# utils.role_feasibility so the pre-mutation guard, check_preflight, and the
# selector surfaces all classify "can't manage this role" identically; the rest
# are apply-specific outcomes.
PROMOTION_LOST = "promotion_lost"
MEMBERSHIP_CHANGED = "membership_changed"
MEMBER_NOT_CACHED = "member_not_cached"
FORBIDDEN = "forbidden"
NOT_FOUND = "not_found"
HTTP_ERROR = "http_error"
UNKNOWN = "unknown"

_FAILURE_LABELS: dict[str, str] = {
    BOT_MISSING_MANAGE_ROLES: "missing Manage Roles",
    ABOVE_BOT: "role above my top role",
    MANAGED: "integration-managed role",
    EVERYONE: "the @everyone role",
    "rule_changed": "role rules changed, check roles again",
    "timer_uncertain": "review temporary role membership",
    "role_exempt": "member holds an exempt role",
    PROMOTION_LOST: "higher tier missing, check roles again",
    MEMBERSHIP_CHANGED: "membership changed, check roles again",
    MEMBER_NOT_CACHED: "member not in cache",
    FORBIDDEN: "permission denied",
    NOT_FOUND: "member or role not found",
    HTTP_ERROR: "Discord API error",
    UNKNOWN: "unexpected error",
}


@dataclass(frozen=True)
class ApplyError:
    """One classified per-member failure from :func:`apply`.

    ``code`` is a stable reason token (the :mod:`utils.role_feasibility` codes
    for manageability blockers, plus the apply-specific ones above) so operator
    and diagnostics surfaces can group failures by *cause* instead of parsing
    free text.  ``phase`` is where it happened: ``"lookup"`` (member not cached),
    ``"preflight"`` (a role the bot can't manage) or ``"mutate"`` (the Discord
    call raised).
    """

    member_id: int
    phase: str
    code: str
    detail: str


@dataclass(frozen=True)
class ApplyResult:
    """Outcome of :func:`apply`."""

    attempted: int = 0
    succeeded: int = 0
    failed: int = 0
    skipped: int = 0
    failures: tuple[ApplyError, ...] = ()

    @property
    def errors(self) -> tuple[str, ...]:
        """Back-compat human-readable failure strings (``failures`` is the
        structured form).
        """
        return tuple(f"member {f.member_id}: {f.detail}" for f in self.failures)

    def failure_counts(self) -> dict[str, int]:
        """``{reason_code: count}`` over :attr:`failures`, busiest cause first."""
        counts: dict[str, int] = {}
        for f in self.failures:
            counts[f.code] = counts.get(f.code, 0) + 1
        return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))


def summarize_failures(result: ApplyResult) -> str:
    """Compact ``"missing Manage Roles: 26, role above my top role: 2"`` summary
    of a result's failures (busiest first), or ``""`` when there were none.
    """
    return ", ".join(
        f"{_FAILURE_LABELS.get(code, code)}: {n}"
        for code, n in result.failure_counts().items()
    )


# ---------------------------------------------------------------------------
# Pure decision logic
# ---------------------------------------------------------------------------


def _normalize(name: str | None) -> str:
    return (name or "").strip().lower()


def legacy_role_matches(guild: Any, name: str) -> list[Any]:
    """Ambiguity prevents assignment, but does not mean the role is missing."""
    norm = _normalize(name)
    return [
        role
        for role in getattr(guild, "roles", ()) or ()
        if _normalize(role.name) == norm
    ]


def _resolve_role(guild: Any, name: str) -> Any | None:
    """Legacy rows can only identify a role by an unambiguous name."""
    matches = legacy_role_matches(guild, name)
    return matches[0] if len(matches) == 1 else None


def _resolve_threshold_role(guild: Any, threshold: RoleThreshold) -> Any | None:
    """Resolve a threshold to its current role — id-first, then normalized name.

    Iterating ``guild.roles`` (never ``guild.get_role``) keeps the cache-only
    contract and the no-raw-lookup invariant.  Id-first means a renamed role
    still resolves to the same tier; ``role_id=None`` (legacy rows) falls back to
    a unique name. Never substitute a namesake for a deleted role.
    """
    rid = getattr(threshold, "role_id", None)
    if rid is not None:
        for role in getattr(guild, "roles", ()) or ():
            if getattr(role, "id", None) == rid:
                return role
        return None
    return _resolve_role(guild, threshold.role_name)


def compute_assignments(
    guild: Any,
    thresholds: list[RoleThreshold] | tuple[RoleThreshold, ...],
    *,
    exempt_role_ids: frozenset[int] = frozenset(),
    keep_previous_tier: bool = False,
    timed: frozenset[tuple[int, int]] = frozenset(),
    now: datetime | None = None,
    time_schedule: tuple[RoleThreshold, ...] | None = None,
) -> tuple[Assignment, ...]:
    """Walk ``guild.members`` and produce planned operations.

    Pure: no Discord API mutation, no DB writes. The result is what
    :func:`apply` would do if invoked with ``dry_run=False``.

    ``exempt_role_ids`` — members holding any of these roles are skipped
    entirely (the time-exempt set from ``role_automation_exemptions``).
    ``keep_previous_tier`` — when ``True`` the previously-earned tier
    roles are kept instead of being removed on promotion (the
    ``time_roles_stack`` toggle). Schedule-backed legacy callers always
    retain existing tiers until sole-source retirement can be proven.
    """
    if now is None:
        now = datetime.now(tz=timezone.utc)
    if not thresholds:
        return ()

    # Keep identity through planning. A menu role can share a tier's name.
    resolved = [
        (role, t)
        for t in thresholds
        if (role := _resolve_threshold_role(guild, t)) is not None
    ]
    if not resolved:
        return ()
    roles = {role.id: role for role, _ in resolved}
    days_by_id = {role.id: tier.days_required for role, tier in resolved}
    # A missing link is a gap in progression, not permission to award an
    # earlier tier. Keep unresolved dates without resolving a name to an ID.
    blocked_days: set[int] = set()
    if time_schedule is not None:
        day_counts = Counter(t.days_required for t in time_schedule)
        id_counts = Counter(t.role_id for t in time_schedule)
        blocked_days = {
            t.days_required
            for t in time_schedule
            if day_counts[t.days_required] != 1
            or t.role_id not in roles
            or id_counts[t.role_id] != 1
        }
        # Linking the last missing rule must not enable removals. A complete
        # schedule proves configuration, never the source of a held role.
        # Only the independent grant coordinator can retire a proven source.
        keep_previous_tier = True
    xp_protected = {role.id for role, tier in resolved if tier.also_xp_reward}
    progression = sorted(days_by_id, key=days_by_id.__getitem__)
    rank = {rid: index for index, rid in enumerate(progression)}

    out: list[Assignment] = []
    for member in getattr(guild, "members", ()) or ():
        if getattr(member, "bot", False):
            continue
        if any(
            getattr(r, "id", None) in exempt_role_ids
            for r in getattr(member, "roles", ())
        ):
            continue
        joined_at = getattr(member, "joined_at", None)
        if not isinstance(joined_at, datetime) or joined_at.utcoffset() is None:
            continue

        days = (now - joined_at).days

        target_id = next(
            (rid for rid in reversed(progression) if days >= days_by_id[rid]), None
        )
        if blocked_days:
            due = max((day for day in blocked_days if day <= days), default=None)
            if due is not None and (target_id is None or days_by_id[target_id] <= due):
                continue
        target_role = roles[target_id] if target_id is not None else None
        member_roles = list(getattr(member, "roles", ()) or ())
        # An independently timed tier is neither permanent progress nor
        # ours to remove. A qualifying target needs an idempotent grant
        # even if it is still visible while the expiry sweep is pending.
        held = {r.id for r in member_roles if (member.id, r.id) not in timed}
        if target_id is not None and any(
            rank[rid] > rank[target_id] for rid in held if rid in rank
        ):
            continue  # never demote

        to_remove = [
            r
            for r in member_roles
            if not keep_previous_tier
            and r.id in held
            and r.id in rank
            and r.id != target_id
            and r.id not in xp_protected
        ]

        add_role_id = target_role.id if target_role else None
        add_role_name = target_role.name if target_role else None
        already_assigned = target_id in held

        if not to_remove and (already_assigned or target_id is None):
            continue  # no-op

        if target_role and not already_assigned and not to_remove:
            reason = (
                f"{member.display_name} has {days} day(s) in guild; "
                f"earns role '{target_role.name}'."
            )
        elif to_remove and target_role and not already_assigned:
            reason = (
                f"{member.display_name} has {days} day(s); promote to "
                f"'{target_role.name}', remove "
                f"{[r.name for r in to_remove]}."
            )
        elif to_remove and not target_role:
            reason = (
                f"{member.display_name} no longer earns any progression "
                f"role at {days} day(s); remove "
                f"{[r.name for r in to_remove]}."
            )
        else:
            reason = "no-op"

        out.append(
            Assignment(
                member_id=member.id,
                member_display=getattr(
                    member,
                    "display_name",
                    str(member.id),
                ),
                add_role_id=add_role_id if not already_assigned else None,
                add_role_name=add_role_name if not already_assigned else None,
                remove_role_ids=tuple(r.id for r in to_remove),
                remove_role_names=tuple(r.name for r in to_remove),
                reason=reason,
                days_in_guild=days,
                joined_at=joined_at,
                keep_role_id=target_id if to_remove else None,
                exempt_ids=exempt_role_ids,
                timed_target=(member.id, target_id) in timed,
                time_schedule=time_schedule,
            ),
        )

    return tuple(out)


def explain_assignment_for(
    guild: Any,
    member: Any,
    thresholds: list[RoleThreshold] | tuple[RoleThreshold, ...],
    *,
    exempt_role_ids: frozenset[int] = frozenset(),
    keep_previous_tier: bool = False,
    timed: frozenset[tuple[int, int]] = frozenset(),
    now: datetime | None = None,
    time_schedule: tuple[RoleThreshold, ...] | None = None,
) -> Assignment | None:
    """Return the planned operation for one member, or ``None`` if
    no change is needed.
    """
    fake_guild = _SingleMemberGuild(guild, member)
    plans = compute_assignments(
        fake_guild,
        thresholds,
        exempt_role_ids=exempt_role_ids,
        keep_previous_tier=keep_previous_tier,
        timed=timed,
        now=now,
        time_schedule=time_schedule,
    )
    return plans[0] if plans else None


class _SingleMemberGuild:
    """Tiny adapter that exposes one member as ``guild.members``."""

    def __init__(self, guild: Any, member: Any) -> None:
        self._guild = guild
        self._member = member

    @property
    def roles(self):
        return getattr(self._guild, "roles", ()) or ()

    @property
    def members(self):
        return (self._member,)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._guild, name)


# ---------------------------------------------------------------------------
# Preflight checks
# ---------------------------------------------------------------------------


def _bot_has_manage_roles(me: Any) -> bool:
    """Whether ``guild.me`` carries the ``manage_roles`` permission.

    Shared by :func:`check_preflight` and :func:`apply` so the owner-facing
    report and the mutation guard can never disagree on the permission state.
    """
    return bool(
        getattr(getattr(me, "guild_permissions", None), "manage_roles", False),
    )


def check_preflight(
    guild: Any,
    thresholds: list[RoleThreshold] | tuple[RoleThreshold, ...],
) -> PreflightResult:
    """Permission + hierarchy + missing-role check.

    Returns a :class:`PreflightResult` whose ``ok`` is True iff:

    * The bot has ``manage_roles``.
    * Every progression role exists in the guild.
    * Every progression role's position is below the bot's top role.
    """
    me = getattr(guild, "me", None)
    if me is None:
        return PreflightResult(
            bot_has_manage_roles=False,
            missing_roles=tuple(t.role_name for t in thresholds),
        )
    bot_has_manage = _bot_has_manage_roles(me)

    missing: list[str] = []
    blockers: list[str] = []
    for t in thresholds:
        # Resolve id-first (mirrors compute_assignments / apply) so a renamed
        # role with a persisted role_id is NOT reported "missing" — the parity
        # the old name-only lookup silently broke.
        role = _resolve_threshold_role(guild, t)
        if role is None:
            missing.append(t.role_name)
            continue
        # Delegate the hierarchy verdict to the single source of truth, which
        # compares with Discord's (position, id) tiebreak — raw `position >=`
        # mis-flagged roles that merely tie the bot's position (the common case
        # when every role sits at position 1).
        if evaluate_role(role, bot_member=me).code == ABOVE_BOT:
            blockers.append(t.role_name)

    return PreflightResult(
        bot_has_manage_roles=bot_has_manage,
        hierarchy_blockers=tuple(blockers),
        missing_roles=tuple(missing),
    )


# ---------------------------------------------------------------------------
# Apply
# ---------------------------------------------------------------------------


def _classify_exception(exc: Exception) -> tuple[str, bool]:
    """Map a mutation exception to ``(reason_code, is_unexpected)``.

    Predictable Discord conditions — permission denied, gone member/role, a
    transient HTTP error — are *expected operational states*, not bot faults,
    so they return ``is_unexpected=False``: the caller logs them at WARNING and
    they stay out of the ERROR-only health surface.  Anything else is genuinely
    unexpected and is logged with a traceback at ERROR.
    """
    if isinstance(exc, discord.Forbidden):
        return FORBIDDEN, False
    if isinstance(exc, discord.NotFound):
        return NOT_FOUND, False
    if isinstance(exc, discord.HTTPException):
        return HTTP_ERROR, False
    return UNKNOWN, True


def _blocking_verdict(guild: Any, me: Any, plan: Assignment) -> ApplyError | None:
    """Classified :class:`ApplyError` if any role this plan touches is
    unmanageable by the bot, else ``None``.

    Delegates the per-role verdict to
    :func:`utils.role_feasibility.evaluate_role` — the single source of truth
    for "can the bot manage this role?" — so the pre-mutation guard,
    :func:`check_preflight`, and the selector surfaces can never drift.  With
    ``me`` unresolved (``guild.me is None``) the bot hierarchy / permission
    checks are skipped, so the mutation is attempted and any raise classified;
    we never assume a failure we cannot prove.
    """
    roles_by_id = {
        r.id: r for r in (getattr(guild, "roles", ()) or ()) if getattr(r, "id", None)
    }
    touched: list[int] = []
    if plan.add_role_id is not None:
        touched.append(plan.add_role_id)
    touched.extend(plan.remove_role_ids)
    for rid in touched:
        if rid not in roles_by_id:
            return ApplyError(
                member_id=plan.member_id,
                phase="preflight",
                code=NOT_FOUND,
                detail=f"role {rid} no longer exists",
            )
        role = roles_by_id[rid]
        verdict = evaluate_role(role, bot_member=me)
        if not verdict.ok:
            return ApplyError(
                member_id=plan.member_id,
                phase="preflight",
                code=verdict.code,
                detail=f"role '{verdict.role_name}': {verdict.reason}",
            )
    return None


async def apply(
    guild: Any,
    assignments: tuple[Assignment, ...] | list[Assignment],
    *,
    dry_run: bool = False,
    actor_id: int | None = None,
    actor_type: str = "system",
) -> ApplyResult:
    """Apply ``assignments`` to the live guild.

    Preflight-guarded at the mutation point: before any API call the bot's
    ability to manage each touched role is checked via
    :func:`utils.role_feasibility.evaluate_role`.  Predictable blockers — the
    bot missing ``manage_roles`` or a progression role sitting at/above the
    bot's top role — are recorded as classified :class:`ApplyError` failures and
    logged once for the batch, instead of letting every member raise a 403 and
    flood the ERROR log / health surface (the "26 role automation errors" shape).
    Each remaining member is still handled in isolation: an unexpected exception
    increments the failure counter but does NOT abort the batch and is logged
    with a traceback. Every successful change emits ``audit.action_recorded``
    via the Track 1 shared helper.
    """
    if dry_run:
        return ApplyResult(
            attempted=len(assignments),
            skipped=len(assignments),
        )

    me = getattr(guild, "me", None)
    guild_id = getattr(guild, "id", "?")

    # Systemic guard: if the bot demonstrably lacks Manage Roles, every
    # add/remove would 403 once per member.  Catch it once, skip the batch, and
    # return classified failures — no per-member ERROR tracebacks.
    if me is not None and not _bot_has_manage_roles(me):
        logger.warning(
            "role_automation.apply: skipping %d assignment(s) in guild=%s — "
            "bot lacks the Manage Roles permission.",
            len(assignments),
            guild_id,
        )
        return ApplyResult(
            attempted=len(assignments),
            failed=len(assignments),
            failures=tuple(
                ApplyError(
                    member_id=p.member_id,
                    phase="preflight",
                    code=BOT_MISSING_MANAGE_ROLES,
                    detail="bot lacks the Manage Roles permission",
                )
                for p in assignments
            ),
        )

    attempted = 0
    succeeded = 0
    preflight_blocked = 0
    failures: list[ApplyError] = []

    for plan in assignments:
        attempted += 1
        try:
            blocked = await _apply_single(
                guild.id, plan.member_id, guild, plan, actor_id, actor_type
            )
            if blocked is not None:
                preflight_blocked += 1
                failures.append(blocked)
                continue
            succeeded += 1
        except Exception as exc:  # noqa: BLE001 — per-member boundary
            code, unexpected = _classify_exception(exc)
            failures.append(
                ApplyError(
                    member_id=plan.member_id,
                    phase="mutate",
                    code=code,
                    detail=f"{type(exc).__name__}: {exc}",
                ),
            )
            if unexpected:
                logger.exception(
                    "role_automation.apply: failed for member=%d",
                    plan.member_id,
                )
            else:
                logger.warning(
                    "role_automation.apply: %s for member=%d: %s",
                    code,
                    plan.member_id,
                    exc,
                )

    # One WARNING for the whole batch of predictable, pre-empted blockers — keeps
    # a roster-wide misconfiguration out of the ERROR-only health surface while
    # still recording it (and the structured result drives the operator surface).
    if preflight_blocked:
        logger.warning(
            "role_automation.apply: skipped %d assignment(s) in guild=%s — "
            "member or role checks failed (%s).",
            preflight_blocked,
            guild_id,
            summarize_failures(ApplyResult(failures=tuple(failures))),
        )

    return ApplyResult(
        attempted=attempted,
        succeeded=succeeded,
        failed=len(failures),
        failures=tuple(failures),
    )


def plan_role(member: Any, role: Any, reason: str) -> Assignment:
    """The assignment that gives one member one role and takes nothing."""
    return Assignment(
        member_id=member.id,
        member_display=member.display_name,
        add_role_id=role.id,
        add_role_name=role.name,
        remove_role_ids=(),
        remove_role_names=(),
        reason=reason,
        days_in_guild=0,
        joined_at=getattr(member, "joined_at", None),
    )


async def give_role(member: Any, role: Any, reason: str) -> ApplyResult:
    """Give one member one role, through :func:`apply`'s checks and audit."""
    return await apply(
        member.guild,
        (plan_role(member, role, reason),),
        actor_id=None,
        actor_type="system",
    )


def _current_member(guild: Any, plan: Assignment) -> discord.Member | ApplyError:
    """A user ID can outlive a membership. Re-read inside the member turn."""
    member = resources.resolve_member(guild, plan.member_id)
    if member is None:
        return ApplyError(
            member_id=plan.member_id,
            phase="lookup",
            code=MEMBER_NOT_CACHED,
            detail="member not in guild cache",
        )
    if (
        guild.unavailable
        or member.id != plan.member_id
        or member.guild is not guild
        or not isinstance(plan.joined_at, datetime)
        or plan.joined_at.utcoffset() is None
        or member.joined_at != plan.joined_at
    ):
        return ApplyError(
            member_id=plan.member_id,
            phase="lookup",
            code=MEMBERSHIP_CHANGED,
            detail="membership changed since planning",
        )
    blocked = _blocking_verdict(guild, getattr(guild, "me", None), plan)
    if blocked is not None:
        return blocked
    return member


async def _verified_member(
    guild: Any, plan: Assignment, *, required_role: int | None = None
) -> discord.Member | ApplyError:
    """Check the cached join and role IDs on both sides of the Discord read."""
    cached = _current_member(guild, plan)
    if isinstance(cached, ApplyError):
        return cached
    fresh: discord.Member = await guild.fetch_member(plan.member_id)
    if plan.xp_dispatch is not None:
        from services import xp_role_sync

        if not await xp_role_sync.dispatch_current(guild.id, plan):
            return ApplyError(
                plan.member_id,
                "lookup",
                "rule_changed",
                "Check XP roles and level again",
            )
    if plan.time_schedule is not None:
        from utils.db import roles as roles_db

        current = time_thresholds_from_rows(
            await roles_db.get_role_thresholds(guild.id)
        )
        if Counter(current) != Counter(plan.time_schedule):
            return ApplyError(
                plan.member_id, "lookup", "rule_changed", "Check time roles again"
            )
    cached = _current_member(guild, plan)
    if isinstance(cached, ApplyError):
        return cached
    if (
        fresh.id != plan.member_id
        or fresh.guild is not guild
        or fresh.joined_at != plan.joined_at
    ):
        return ApplyError(
            member_id=plan.member_id,
            phase="lookup",
            code=MEMBERSHIP_CHANGED,
            detail="Discord could not confirm the planned membership",
        )
    if plan.exempt_ids and any(
        role.id in plan.exempt_ids
        for witness in (fresh, cached)
        for role in witness.roles
    ):
        return ApplyError(
            member_id=plan.member_id,
            phase="lookup",
            code="role_exempt",
            detail="Member now holds an exempt role",
        )
    if required_role is not None and not any(
        role.id == required_role for role in fresh.roles
    ):
        return ApplyError(
            member_id=plan.member_id,
            phase="lookup",
            code=PROMOTION_LOST,
            detail=f"role {required_role} missing after promotion, cleanup stopped",
        )
    return fresh


async def current_timer_ids(
    guild_id: int, user_id: int, joined: datetime | None
) -> set[int]:
    """Only dated timers originating within this membership can be promoted."""
    from utils.db import role_grants

    if not isinstance(joined, datetime) or joined.utcoffset() is None:
        return set()
    result: set[int] = set()
    rows = await role_grants.list_for_member(guild_id, user_id)
    observed = datetime.now(timezone.utc)
    for row in rows:
        created = row.get("created_at")
        deadline = row.get("expires_at")
        if (
            row.get("expiry_started_at") is None
            and isinstance(created, datetime)
            and created.utcoffset() is not None
            and isinstance(deadline, datetime)
            and deadline.utcoffset() is not None
            and joined <= created <= observed
            and created < deadline
        ):
            result.add(row["role_id"])
    return result


@one_at_a_time
async def _apply_single(
    guild_id: int,
    user_id: int,
    guild: Any,
    plan: Assignment,
    actor_id: int | None,
    actor_type: str,
) -> ApplyError | None:
    """Share the member's turn with menus, reactions and temporary grants."""
    from services.role_cutover import PAUSED, legacy_blocked

    if legacy_blocked(guild_id):
        return ApplyError(user_id, "preflight", "ownership_paused", PAUSED)

    from utils.db import role_grants

    occurred_at = datetime.now(tz=timezone.utc)

    # Keep the previous tier if Discord rejects the promotion. An interrupted
    # cleanup can be reconciled by the next pass while both tiers are held.
    if plan.add_role_id is not None:
        if plan.timed_target and plan.add_role_id not in await current_timer_ids(
            guild_id, user_id, plan.joined_at
        ):
            return ApplyError(
                user_id, "lookup", "timer_uncertain", "Check the original timer"
            )
        member = await _verified_member(guild, plan)
        if isinstance(member, ApplyError):
            return member
        target = next(
            (r for r in getattr(guild, "roles", ()) or () if r.id == plan.add_role_id),
            None,
        )
        if target is not None:
            await member.add_roles(
                target,
                reason="role_automation:promote",
            )
            # A timer can also appear after planning. Retire only after
            # Discord accepted the permanent grant, before tier cleanup.
            from services import role_grants_service

            try:
                # A replacement membership must not lose its timer while the
                # original promotion is in flight. Still audit the accepted add.
                current = _current_member(guild, plan)
                if isinstance(current, ApplyError):
                    return current
                # Only a real timer warrants another Discord read. An accepted
                # add is not proof the role survived a concurrent staff edit.
                timers = await role_grants.timed_roles(guild_id, user_id)
                if (user_id, target.id) in timers:
                    if target.id not in await current_timer_ids(
                        guild_id, user_id, plan.joined_at
                    ):
                        return ApplyError(
                            user_id, "lookup", "timer_uncertain", "Timer not verified"
                        )
                    verified = await _verified_member(
                        guild, plan, required_role=target.id
                    )
                    if isinstance(verified, ApplyError):
                        return verified
                    await role_grants_service.retire_timer(guild_id, user_id, target.id)
            finally:
                await emit_audit_action(
                    mutation_id=f"role_automation:{user_id}:{occurred_at.timestamp()}",
                    subsystem="role_automation",
                    mutation_type="assign_role",
                    target=f"member:{member.id}",
                    scope="guild",
                    guild_id=guild_id,
                    prev_value=None,
                    new_value=plan.add_role_name,
                    actor_id=actor_id,
                    actor_type=actor_type,
                    occurred_at=occurred_at,
                )

    if plan.remove_role_ids:
        # A separate grant may have landed while this plan waited.
        timed = await role_grants.timed_roles(guild_id, user_id)
        if plan.add_role_id is None and (user_id, plan.keep_role_id) in timed:
            return ApplyError(
                member_id=user_id,
                phase="lookup",
                code=PROMOTION_LOST,
                detail="Higher tier now temporary, cleanup stopped",
            )
        member = await _verified_member(
            guild, plan, required_role=plan.add_role_id or plan.keep_role_id
        )
        if isinstance(member, ApplyError):
            return member
        roles_to_remove = [
            r
            for r in getattr(guild, "roles", ()) or ()
            if r.id in plan.remove_role_ids and (user_id, r.id) not in timed
        ]
        if roles_to_remove:
            await member.remove_roles(
                *roles_to_remove,
                reason="role_automation:demote",
            )
            await emit_audit_action(
                mutation_id=f"role_automation:{user_id}:{occurred_at.timestamp()}",
                subsystem="role_automation",
                mutation_type="remove_role",
                target=f"member:{member.id}",
                scope="guild",
                guild_id=guild_id,
                prev_value=",".join(r.name for r in roles_to_remove),
                new_value=None,
                actor_id=actor_id,
                actor_type=actor_type,
                occurred_at=occurred_at,
            )
    return None


# ---------------------------------------------------------------------------
# Threshold writes (audited service seam)
# ---------------------------------------------------------------------------
#
# The auto-role thresholds (time-in-server / XP level) have no dedicated
# mutation pipeline — the panels write them straight through
# ``utils.db.roles``.  These two functions give the threshold writes a
# single audited seam so the setup wizard's ``set_role_threshold`` op can
# route through a *service* (not raw DB) and the change surfaces on the
# audit channel, mirroring how the setup dispatcher's cog-routing arm
# handles a no-pipeline write (route through a service + emit
# ``audit.action_recorded``).  ``role_id`` / ``display_name`` are captured
# (PR6 id-groundwork) so a later rename does not orphan the tier.


async def set_time_threshold(
    *,
    guild_id: int,
    role_id: int | None,
    role_name: str,
    days: int,
    actor_id: int | None,
    actor_type: str = "user",
) -> str:
    """Set a role's time-in-server auto-assign threshold (days).

    Persists through the canonical :mod:`utils.db.roles` layer, then
    emits the ``audit.action_recorded`` companion.  Returns the
    ``mutation_id``.

    ``role_id`` is normally the resolved Discord role id (selector-driven
    panels capture it so a later rename does not orphan the tier).  It is
    ``None`` for legacy records only. The live command requires a resolved
    role. Unlinked rows cannot authorize automatic assignment.
    """
    import uuid

    from utils.db import roles as roles_db

    mutation_id = str(uuid.uuid4())
    await roles_db.set_role_threshold(
        guild_id,
        role_name,
        days,
        role_id=role_id,
        display_name=role_name,
    )
    await emit_audit_action(
        mutation_id=mutation_id,
        subsystem="role_automation",
        mutation_type="set_time_threshold",
        target=f"role:{role_id}" if role_id is not None else f"role:{role_name}",
        scope="guild",
        guild_id=guild_id,
        prev_value=None,
        new_value=f"{days}d",
        actor_id=actor_id,
        actor_type=actor_type,
        occurred_at=datetime.now(tz=timezone.utc),
    )
    return mutation_id


async def set_xp_threshold(
    *,
    guild_id: int,
    role_id: int | None,
    role_name: str,
    level: int,
    actor_id: int | None,
    actor_type: str = "user",
    auto_assign: bool = True,
) -> str:
    """Set a role's XP-level auto-assign threshold.

    Persists via :mod:`utils.db.roles`, invalidates the XP-threshold
    cache so the live XP listener picks the change up, then emits the
    audit companion.  Returns the ``mutation_id``.

    ``role_id`` is the resolved Discord role id when the caller has one
    (every panel does); it is ``None`` only for a name-keyed write where the
    role id is not available, in which case the audit target falls back to the
    role name.
    """
    import uuid

    from utils.db import roles as roles_db
    from utils.guild_config_accessors import invalidate_xp_threshold_roles

    mutation_id = str(uuid.uuid4())
    await roles_db.set_role_xp_threshold(
        guild_id,
        role_name,
        level,
        auto_assign,
        role_id=role_id,
        display_name=role_name,
    )
    invalidate_xp_threshold_roles(guild_id)
    await emit_audit_action(
        mutation_id=mutation_id,
        subsystem="role_automation",
        mutation_type="set_xp_threshold",
        target=f"role:{role_id}" if role_id is not None else f"role:{role_name}",
        scope="guild",
        guild_id=guild_id,
        prev_value=None,
        new_value=f"L{level}",
        actor_id=actor_id,
        actor_type=actor_type,
        occurred_at=datetime.now(tz=timezone.utc),
    )
    return mutation_id


async def _threshold_row(guild_id: int, role_name: str) -> dict | None:
    """Return the stored threshold row for ``role_name``, or ``None``.

    Exact-name match: every clear caller passes the stored ``role_name``
    (panel selects are built from the rows; the legacy command resolves
    the stored name before calling).
    """
    from utils.db import roles as roles_db

    rows = await roles_db.get_role_thresholds(guild_id)
    return next((r for r in rows if r["role_name"] == role_name), None)


async def clear_time_threshold(
    *,
    guild_id: int,
    role_name: str,
    role_id: int | None,
    actor_id: int | None,
    actor_type: str = "user",
    expected_days: int | None = None,
) -> str:
    """Clear a role's *time* tier (field-specific; preserves any XP tier).

    The audited counterpart to :func:`set_time_threshold` for removals:
    reads the old row (real ``prev_value`` + id-keyed audit target),
    clears via the field-specific
    :func:`utils.db.roles.clear_role_time_threshold` (the row drops only
    when no XP tier remains), refreshes the F-1 XP-role cache (the drop
    can remove a row the cache derives from), then emits the audit
    companion.  Returns the ``mutation_id``.
    """
    import uuid

    from utils.db import roles as roles_db
    from utils.guild_config_accessors import invalidate_xp_threshold_roles

    old = await _threshold_row(guild_id, role_name)
    if (
        old is None
        or old.get("role_id") != role_id
        or (expected_days is not None and old.get("days_required") != expected_days)
    ):
        raise roles_db.ThresholdConflictError(
            "Rule changed. Reopen the list and try again."
        )
    mutation_id = str(uuid.uuid4())
    if expected_days is None:
        await roles_db.clear_role_time_threshold(guild_id, role_name, role_id=role_id)
    else:
        await roles_db.clear_role_time_threshold(
            guild_id, role_name, role_id=role_id, expected_days=expected_days
        )
    invalidate_xp_threshold_roles(guild_id)
    prev_days = old.get("days_required")
    await emit_audit_action(
        mutation_id=mutation_id,
        subsystem="role_automation",
        mutation_type="clear_time_threshold",
        target=f"role:{role_id}" if role_id is not None else f"role:{role_name}",
        scope="guild",
        guild_id=guild_id,
        prev_value=f"{prev_days}d" if prev_days is not None else None,
        new_value=None,
        actor_id=actor_id,
        actor_type=actor_type,
        occurred_at=datetime.now(tz=timezone.utc),
    )
    return mutation_id


async def clear_xp_threshold(
    *,
    guild_id: int,
    role_name: str,
    role_id: int | None,
    actor_id: int | None,
    actor_type: str = "user",
) -> str:
    """Clear a role's *XP* automation (field-specific; preserves any time tier).

    The audited counterpart to :func:`set_xp_threshold` for removals:
    reads the old row (real ``prev_value`` + id-keyed audit target),
    clears via the field-specific
    :func:`utils.db.roles.clear_role_xp_threshold` (the row drops only
    when no time tier remains), invalidates the XP-threshold cache so
    the live XP listener picks the change up, then emits the audit
    companion.  Returns the ``mutation_id``.
    """
    import uuid

    from utils.db import roles as roles_db
    from utils.guild_config_accessors import invalidate_xp_threshold_roles

    old = await _threshold_row(guild_id, role_name)
    if old is None or old.get("role_id") != role_id:
        raise roles_db.ThresholdConflictError(
            "Rule changed. Reopen the list and try again."
        )
    mutation_id = str(uuid.uuid4())
    await roles_db.clear_role_xp_threshold(guild_id, role_name, role_id=role_id)
    invalidate_xp_threshold_roles(guild_id)
    prev_level = old.get("level_required")
    await emit_audit_action(
        mutation_id=mutation_id,
        subsystem="role_automation",
        mutation_type="clear_xp_threshold",
        target=f"role:{role_id}" if role_id is not None else f"role:{role_name}",
        scope="guild",
        guild_id=guild_id,
        prev_value=f"L{prev_level}" if prev_level is not None else None,
        new_value=None,
        actor_id=actor_id,
        actor_type=actor_type,
        occurred_at=datetime.now(tz=timezone.utc),
    )
    return mutation_id


__all__ = [
    "ApplyError",
    "ApplyResult",
    "Assignment",
    "PreflightResult",
    "RoleThreshold",
    "XpRoleDispatch",
    "apply",
    "check_preflight",
    "clear_time_threshold",
    "clear_xp_threshold",
    "compute_assignments",
    "explain_assignment_for",
    "give_role",
    "legacy_role_matches",
    "plan_role",
    "set_time_threshold",
    "set_xp_threshold",
    "summarize_failures",
]

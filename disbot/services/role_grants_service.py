"""Temporary role grants — the audited grant + expiry-sweep seam (PR 4).

Carl-bot's timed roles are a Patreon perk; this offers them free. An operator
grants a role "for 2h" (``!temprole`` / a future menu option); the grant is
persisted with an ``expires_at`` and ``RoleGrantsCog`` periodically calls
:func:`sweep_expired` to remove the role once it lapses.

All DB access goes through :mod:`utils.db.role_grants`; both the grant and the
expiry removal emit ``audit.action_recorded`` (the grant as an ``admin`` action,
the expiry as a ``system`` one), per the mutation contract
(``docs/runtime_contracts.md`` §9).
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone

import discord

from core.runtime import resources
from core.runtime.permission_checks import member_has_perms_or_owner
from utils import role_feasibility
from utils.db import role_grants as grants_db
from utils.discord_retry import DISCORD_ERRORS
from utils.member_turns import one_at_a_time
from utils.membership import same_membership

logger = logging.getLogger("bot.services.role_grants")
SWEEP_MINUTES = 5


def _utcnow() -> datetime:
    return datetime.now(tz=timezone.utc)


class GrantUnavailableError(RuntimeError):
    """A safe, actionable explanation for the command and panel."""


def _current_target(
    guild: discord.Guild, user_id: int, role_id: int, actor_id: int | None
) -> tuple[discord.Member, discord.Role]:
    """The picker and command can both be stale after waiting for a turn."""
    actor = resources.resolve_member(guild, actor_id) if actor_id else None
    if actor is None or not member_has_perms_or_owner(actor, manage_roles=True):
        raise GrantUnavailableError("I need to verify your Manage Roles access again.")
    member = resources.resolve_member(guild, user_id)
    role = resources.resolve_role(guild, role_id=role_id)
    if guild.unavailable or member is None or role is None or guild.me is None:
        raise GrantUnavailableError("Reopen Roles and check the member and role.")
    verdict = role_feasibility.evaluate_role(role, bot_member=guild.me, actor=actor)
    if not verdict.ok:
        raise GrantUnavailableError(
            f"{verdict.reason}. {role_feasibility.remedy_for(verdict.code)}"
        )
    return member, role


async def grant_temp_role(
    guild: discord.Guild,
    member: discord.Member,
    role: discord.Role,
    *,
    seconds: int,
    actor_id: int | None,
) -> datetime:
    """Give ``member`` ``role`` until ``now + seconds`` (audited). Returns the expiry.

    A permanent role must never acquire a timer. Save the expiry before
    calling Discord so a cancelled assignment can still be recovered.
    """
    return await _grant(
        guild.id,
        member.id,
        guild,
        role.id,
        seconds,
        actor_id,
        getattr(member, "joined_at", None),
    )


@one_at_a_time
async def _grant(
    guild_id: int,
    user_id: int,
    guild: discord.Guild,
    role_id: int,
    seconds: int,
    actor_id: int | None,
    joined_at: datetime | None,
) -> datetime:
    if seconds <= 0:
        raise GrantUnavailableError("Choose a positive duration.")
    # Two missing join times compare equal, even across a leave and rejoin.
    if joined_at is None or joined_at.utcoffset() is None:
        raise GrantUnavailableError(
            "I couldn't verify this membership. Choose the member again."
        )
    try:
        rows = await grants_db.list_for_member(guild_id, user_id)
    except Exception as exc:
        logger.exception("role_grants: cannot check existing grant")
        raise GrantUnavailableError("I could not check the timer. Try again.") from exc
    member, role = _current_target(guild, user_id, role_id, actor_id)
    # A preceding self-pick can finish before its gateway event arrives.
    # Check Discord inside the member turn before attaching any timer.
    try:
        current = await guild.fetch_member(user_id)
    except (*DISCORD_ERRORS, OSError) as exc:
        raise GrantUnavailableError(
            "I could not verify the member’s roles. Try again."
        ) from exc
    member, role = _current_target(guild, user_id, role_id, actor_id)
    if not all(
        same_membership(getattr(m, "joined_at", None), joined_at, (guild_id, user_id))
        for m in (member, current)
    ):
        raise GrantUnavailableError("Membership changed. Choose the member again.")
    held = role in current.roles
    timer = next((row for row in rows if row["role_id"] == role_id), None)
    if held and timer is None:
        raise GrantUnavailableError(
            "This member already has that role without a timer. I left it unchanged."
        )
    if held and timer is not None and timer["expires_at"] <= joined_at:
        raise GrantUnavailableError(
            "I couldn't match the timer to this membership. "
            "Check the member's roles and temporary roles before retrying."
        )
    expires_at = _utcnow() + timedelta(seconds=seconds)
    try:
        await grants_db.grant(
            guild_id, user_id, role_id, expires_at, granted_by=actor_id
        )
    except Exception as exc:
        logger.exception("role_grants: could not confirm timer")
        raise GrantUnavailableError(
            "I could not confirm the timer. Check temporary roles before retrying."
        ) from exc
    if not held:
        try:
            member, role = _current_target(guild, user_id, role_id, actor_id)
            if not same_membership(
                getattr(member, "joined_at", None), joined_at, (guild_id, user_id)
            ):
                raise GrantUnavailableError(
                    "Membership changed. Choose the member again."
                )
            if role in member.roles:
                raise GrantUnavailableError(
                    "The member gained this role while I was checking. Try again."
                )
            if _utcnow() >= expires_at:
                raise GrantUnavailableError(
                    "That timer ran out. Try a longer duration."
                )
            await member.add_roles(role, reason="Temporary role")
        except (GrantUnavailableError, discord.Forbidden, discord.NotFound) as exc:
            # No assignment was made. An ambiguous timeout or cancellation
            # instead keeps the durable timer so expiry can still remove it.
            await grants_db.remove(guild_id, user_id, role_id)
            if isinstance(exc, discord.NotFound):
                raise GrantUnavailableError("Check the role and member.") from exc
            raise
        except (*DISCORD_ERRORS, OSError) as exc:
            raise GrantUnavailableError(
                "I could not confirm the role. Check the member before retrying."
            ) from exc
    await _emit(
        guild_id,
        member_id=user_id,
        role_id=role.id,
        mutation_type="grant_temp_role",
        new_value=f"expires={expires_at.isoformat()}",
        actor_id=actor_id,
        actor_type="admin",
    )
    return expires_at


@one_at_a_time
async def retire_timer(guild_id: int, user_id: int, role_id: int) -> None:
    """A permanent assignment must not report success if its timer survives."""
    try:
        await grants_db.remove(guild_id, user_id, role_id)
    except Exception:
        # A lost acknowledgement and a failed DELETE are indistinguishable.
        # Retry only this idempotent write, before a renewal can take the turn.
        logger.warning(
            "role_grants: retrying timer retirement guild=%s member=%s role=%s",
            guild_id,
            user_id,
            role_id,
            exc_info=True,
        )
        await grants_db.remove(guild_id, user_id, role_id)


async def supersede_grants(
    guild_id: int,
    member_id: int,
    role_ids: tuple[int, ...] | list[int],
) -> None:
    """Drop any temp grant for ``role_ids`` after a member's deliberate change.

    A self-pick (role menu or reaction role) that adds or removes a role the
    member held temporarily replaces the temporary grant: without this, the
    sweep — which runs every few minutes — later removes a role the member
    picked again after the nominal expiry (2026-12-21 re-test finding #6).
    Best-effort: a DB blip leaves the old behaviour, never blocks the pick.
    """
    await _supersede(guild_id, member_id, role_ids)


@one_at_a_time
async def _supersede(
    guild_id: int, user_id: int, role_ids: tuple[int, ...] | list[int]
) -> None:
    member_id = user_id
    for role_id in role_ids:
        try:
            await retire_timer(guild_id, member_id, int(role_id))
        except Exception:  # noqa: BLE001 — never fail the member's pick on this
            logger.exception(
                "role_grants: could not supersede grant guild=%s member=%s role=%s",
                guild_id,
                member_id,
                role_id,
            )


async def list_active_grants(
    guild: discord.Guild,
    member_id: int,
    *,
    include_pending: bool = False,
) -> list[tuple[discord.Role, datetime]]:
    """A member's still-active temp grants as ``(role, expires_at)``, soonest first.

    Reads through :func:`utils.db.role_grants.list_for_member` (which returns every
    grant row for the member, oldest expiry first). Exclude expired grants,
    deleted roles and assignments the member no longer has. Pure read.
    Listings can include expired timers still awaiting removal in Discord.
    """
    now = _utcnow()
    try:
        rows = await grants_db.list_for_member(guild.id, member_id)
    except Exception as exc:
        raise GrantUnavailableError("I could not check the timers. Try again.") from exc
    if not rows:
        return []
    member = resources.resolve_member(guild, member_id)
    if member is None:
        raise GrantUnavailableError("I could not check this member’s current roles.")
    active: list[tuple[discord.Role, datetime]] = []
    for row in rows:
        expires_at = row["expires_at"]
        if not include_pending and expires_at <= now:
            continue
        role = resources.resolve_role(guild, role_id=int(row["role_id"]))
        if role is None or role not in member.roles:
            continue
        active.append((role, expires_at))
    return active


class _ExpiryRoles:
    """One lazy REST snapshot per sweep, only for missing cache entries."""

    def __init__(self) -> None:
        self.attempted = False
        self.ids: set[int] | None = None

    async def confirms_absence(self, guild: discord.Guild, role_id: int) -> bool:
        if not self.attempted:
            self.attempted = True
            try:
                self.ids = {r.id for r in await guild.fetch_roles()}
            except (*DISCORD_ERRORS, OSError):
                logger.warning(
                    "Cannot verify missing roles during expiry, retaining timers"
                )
        return self.ids is not None and role_id not in self.ids


# A successful REST removal can precede its gateway event. Remember only
# which members need a fresh read, never a copy of their roles or entitlement.
_recent_expiry: dict[tuple[int, int], object] = {}


def _invalidate_member(guild_id: int, user_id: int) -> None:
    key = (guild_id, user_id)
    marker = _recent_expiry[key] = object()

    def forget() -> None:
        if _recent_expiry.get(key) is marker:
            del _recent_expiry[key]

    asyncio.get_running_loop().call_later(SWEEP_MINUTES * 60, forget)


async def batch_members(
    guild: discord.Guild, *, only: set[int] | None = None
) -> tuple[dict[int, discord.Member], int]:
    """Return safe planning inputs and the number of failed membership checks.

    Read after the timer snapshot. Capture the full refresh list before any
    network calls, even if a slow first lookup outlasts the marker window.
    """
    members = {
        m.id: m
        for m in (getattr(guild, "members", ()) or ())
        if only is None or m.id in only
    }
    refresh = [uid for uid in members if (guild.id, uid) in _recent_expiry]
    failed = 0
    for uid in refresh:
        try:
            members[uid] = await guild.fetch_member(uid)
        except (*DISCORD_ERRORS, OSError):
            # Neither promote nor strip tiers using uncertain membership.
            del members[uid]
            failed += 1
            logger.warning(
                "role_grants: skipped batch member after expiry guild=%s member=%s",
                guild.id,
                uid,
                exc_info=True,
            )
    return members, failed


async def sweep_expired(guild: discord.Guild) -> int:
    """Remove every lapsed temp role in ``guild`` and drop its row.

    Returns the number of grants resolved. A role the bot can no longer manage
    (moved above it) is **kept** so a later sweep retries once hierarchy is
    fixed; a member/role that has gone away is cleaned up with no mutation.
    """
    now = _utcnow()
    expired = await grants_db.list_expired(guild.id, now)
    snapshot = _ExpiryRoles()
    resolved = 0
    for row in expired:
        if await _expire(
            guild.id,
            int(row["member_id"]),
            guild,
            int(row["role_id"]),
            int(row["grant_id"]),
            now,
            snapshot,
        ):
            resolved += 1
    return resolved


@one_at_a_time
async def _expire(
    guild_id: int,
    user_id: int,
    guild: discord.Guild,
    role_id: int,
    grant_id: int,
    cutoff: datetime,
    snapshot: _ExpiryRoles | None = None,
) -> bool:
    # The scan predates this turn. A renewal has the same grant_id, and
    # a deliberate self-pick can have removed the grant altogether.
    deadline = await grants_db.still_expired(guild_id, grant_id, cutoff)
    if not deadline:
        return False
    if guild.unavailable:
        return False
    member = None
    role = resources.resolve_role(guild, role_id=role_id)
    if role is None:
        # Even a fetched Member resolves roles via the guild cache.
        if not await (snapshot or _ExpiryRoles()).confirms_absence(guild, role_id):
            return False
    else:
        # A positive cache hit may still describe a previous membership.
        try:
            member = await guild.fetch_member(user_id)
        except discord.NotFound as exc:
            if exc.code != 10007:  # Only Unknown Member confirms departure.
                return False
            member = None
        except (*DISCORD_ERRORS, OSError):
            return False
        if guild.unavailable or resources.resolve_role(guild, role_id=role_id) is None:
            return False
    if member is None or role is None or role not in member.roles:
        return await grants_db.delete_grant(grant_id, deadline)
    joined = member.joined_at
    if joined is None:
        return False
    # A timer already over at join cannot own this membership's role.
    # A deadline after join cannot establish historical ownership.
    if deadline <= joined:
        return await grants_db.delete_grant(grant_id, deadline)
    if await grants_db.still_expired(guild_id, grant_id, cutoff) != deadline:
        return False
    try:
        await member.remove_roles(role, reason="Temporary role expired")
    except discord.Forbidden:
        logger.warning(
            "role_grants: cannot remove role %s in guild %s, will retry",
            role_id,
            guild_id,
        )
        return False
    except (*DISCORD_ERRORS, OSError):
        return False

    _invalidate_member(guild_id, user_id)
    retired = await grants_db.delete_grant(grant_id, deadline)
    if not retired:
        logger.warning(
            "Temporary role timer changed during Discord removal in guild %s. "
            "Review the member's current roles and timer.",
            guild_id,
        )
    await _emit(
        guild_id,
        member_id=user_id,
        role_id=role_id,
        mutation_type="expire_temp_role",
        new_value=None,
        actor_id=None,
        actor_type="system",
    )
    return retired


async def _emit(
    guild_id: int,
    *,
    member_id: int,
    role_id: int,
    mutation_type: str,
    new_value: str | None,
    actor_id: int | None,
    actor_type: str,
) -> None:
    """Emit ``audit.action_recorded`` for a temp-role grant / expiry."""
    from services.audit_events import emit_audit_action

    await emit_audit_action(
        mutation_id=str(uuid.uuid4()),
        subsystem="role",
        mutation_type=mutation_type,
        target=f"role:{role_id}:member:{member_id}",
        scope="guild",
        guild_id=guild_id,
        prev_value=None,
        new_value=new_value,
        actor_id=actor_id,
        actor_type=actor_type,
        occurred_at=_utcnow(),
    )


__all__ = [
    "SWEEP_MINUTES",
    "GrantUnavailableError",
    "grant_temp_role",
    "list_active_grants",
    "batch_members",
    "sweep_expired",
]

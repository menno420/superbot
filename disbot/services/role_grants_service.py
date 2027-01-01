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

import logging
import uuid
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Protocol

import discord

from core.runtime import resources
from core.runtime.permission_checks import member_has_perms_or_owner
from services.expiry_transport import ExpiryStoppedError, single_expiry_send
from services.role_grant_policy import Delta, Evidence, GrantRequest, Kind, preflight
from utils import role_feasibility
from utils.db import role_grants as grants_db
from utils.discord_retry import DISCORD_ERRORS
from utils.member_turns import one_at_a_time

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
    from services.role_cutover import PAUSED, legacy_blocked

    if legacy_blocked(guild_id):
        raise GrantUnavailableError(PAUSED)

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
    # Capture the timer origin before Discord I/O. A slow database write
    # must not make an old assignment look newer than a subsequent rejoin.
    observed_at = _utcnow()
    # A preceding self-pick can finish before its gateway event arrives.
    # Check Discord inside the member turn before attaching any timer.
    try:
        current = await guild.fetch_member(user_id)
    except (*DISCORD_ERRORS, OSError) as exc:
        raise GrantUnavailableError(
            "I could not verify the member’s roles. Try again."
        ) from exc
    member, role = _current_target(guild, user_id, role_id, actor_id)
    if any(
        m.id != user_id or getattr(m, "joined_at", None) != joined_at
        for m in (member, current)
    ):
        raise GrantUnavailableError("Membership changed. Choose the member again.")
    held = role in current.roles
    timer = next((row for row in rows if row["role_id"] == role_id), None)
    if timer is not None and timer.get("expiry_started_at") is not None:
        raise GrantUnavailableError(
            "A previous removal may have finished. Check the member’s current "
            "roles and the audit log. I left their access unchanged."
        )
    if held and timer is None:
        raise GrantUnavailableError(
            "This member already has that role without a timer. I left it unchanged."
        )
    if (
        held
        and timer is not None
        and (
            not isinstance(timer.get("created_at"), datetime)
            or timer["created_at"].utcoffset() is None
            or timer["created_at"] < joined_at
            or timer["expires_at"] <= joined_at
        )
    ):
        raise GrantUnavailableError(
            "I couldn't match the timer to this membership. "
            "Check the member's roles and temporary roles before retrying."
        )
    if observed_at < joined_at:
        raise GrantUnavailableError("I couldn't verify the membership time. Try again.")
    expires_at = _utcnow() + timedelta(seconds=seconds)
    try:
        await grants_db.grant(
            guild_id,
            user_id,
            role_id,
            expires_at,
            granted_by=actor_id,
            observed_at=observed_at,
            replace_before=None if held else joined_at,
        )
    except Exception as exc:
        logger.exception("role_grants: could not confirm timer")
        raise GrantUnavailableError(
            "I could not confirm the timer. Check temporary roles before retrying."
        ) from exc
    if not held:
        try:
            member, role = _current_target(guild, user_id, role_id, actor_id)
            if getattr(member, "joined_at", None) != joined_at:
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
    from services.role_cutover import PAUSED, legacy_blocked

    if legacy_blocked(guild_id):
        raise GrantUnavailableError(PAUSED)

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
        joined = getattr(member, "joined_at", None)
        if isinstance(joined, datetime) and joined.utcoffset() is not None:
            if row["created_at"] < joined:
                continue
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
        self.denied = 0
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


_last_denial: OrderedDict[int, datetime] = OrderedDict()


async def _report_denied(
    guild: discord.Guild, count: int, now: datetime, review: int = 0
) -> None:
    """One staff warning per guild per hour in this worker, outside member turns."""
    last = _last_denial.get(guild.id)
    if last is not None and now - last < timedelta(hours=1):
        return
    _last_denial[guild.id] = now
    _last_denial.move_to_end(guild.id)
    if len(_last_denial) > 1024:
        _last_denial.popitem(last=False)
    try:
        from services import server_logging

        reasons = []
        if count:
            reasons.append(
                f"Temporary role removals blocked before dispatch: {count}. "
                "Check Manage Roles and move my highest role above the affected "
                "roles. I kept the timers and will check again."
            )
        if review:
            reasons.append(
                f"Temporary role expiries needing review: {review}. "
                "I paused retries to protect possible new grants. Administrators can "
                "open Roles → Diagnostics → Review timers. Check Discord's audit "
                "log before deciding whether to remove access separately."
            )
        # Do not request channel creation or write a false change to history.
        delivered = await server_logging.log_audit_event(
            guild,
            mutation_id=str(uuid.uuid4()),
            subsystem="role",
            mutation_type="temporary_role_expiry_blocked",
            allow_create=False,
            target="Temporary roles",
            scope="guild",
            guild_id=guild.id,
            prev_value=None,
            new_value=" ".join(reasons),
            actor_id=None,
            actor_type="system",
            occurred_at=now.isoformat(),
        )
        if not delivered:
            logger.warning("Expiry warning undelivered in guild %s", guild.id)
    except Exception:
        logger.warning("Expiry warning failed in guild %s", guild.id)


async def sweep_expired(guild: discord.Guild) -> int:
    """Remove every lapsed temp role in ``guild`` and drop its row.

    Returns the number of grants resolved. A role the bot can no longer manage
    (moved above it) is **kept** so a later sweep retries once hierarchy is
    fixed. After dispatch, even a final refusal is ambiguous. A missing
    member or role is cleaned up without a Discord mutation.
    """
    now = _utcnow()
    expired = await grants_db.list_expired(guild.id, now)
    snapshot = _ExpiryRoles()
    resolved = 0
    review = 0
    for row in expired:
        try:
            if await _expire(
                guild.id,
                int(row["member_id"]),
                guild,
                int(row["role_id"]),
                int(row["grant_id"]),
                now,
                snapshot,
                review_required=row.get("expiry_started_at") is not None,
            ):
                resolved += 1
            elif row.get("expiry_started_at") is not None:
                review += 1
        except Exception:
            # One failed timer must not strand unrelated members or suppress
            # a staff notice already queued for a Discord refusal.
            logger.exception(
                "Temporary role expiry interrupted in guild %s. "
                "Check the timer and current access before regranting.",
                guild.id,
            )
    if snapshot.denied or review:
        await _report_denied(guild, snapshot.denied, now, review)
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
    *,
    review_required: bool = False,
) -> bool:
    # The scan predates this turn. A renewal has the same grant_id, and
    # a deliberate self-pick can have removed the grant altogether.
    from services.role_cutover import legacy_blocked

    if legacy_blocked(guild_id):
        return False

    scope = guild_id, grant_id, cutoff, user_id, role_id
    timer = await grants_db.still_expired(*scope)
    if (
        type(timer) is not tuple
        or len(timer) != 2
        or any(not isinstance(t, datetime) or t.utcoffset() is None for t in timer)
    ):
        return False
    created, deadline = timer
    if deadline > cutoff or guild.id != guild_id:
        return False
    if guild.unavailable:
        return False
    original = resources.resolve_member(guild, user_id)
    member = None
    role = resources.resolve_role(guild, role_id=role_id)
    # A cache miss alone cannot overrule REST. A role transition observed
    # while waiting is different: refuse to act on an older snapshot.
    cached_before = role is not None and original is not None and role in original.roles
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
    if member is not None and member.id != user_id:
        return False
    if member is None or role is None or role not in member.roles:
        return await grants_db.delete_grant(grant_id, deadline)
    joined = member.joined_at
    if not isinstance(joined, datetime) or joined.utcoffset() is None:
        return False
    # A timer already over at join cannot own this membership's role.
    # A deadline after join cannot establish historical ownership.
    if deadline <= joined:
        return await grants_db.delete_grant(grant_id, deadline)
    if review_required:
        # A previous dispatch might have succeeded. Only absence or a
        # subsequent membership can close it without a staff decision.
        return False
    if created < joined:
        # Legacy renewals preserved created_at. We cannot distinguish a
        # manual re-grant from a later renewal, so never remove access.
        # Reserve the exact row for staff review without sending a DELETE.
        # A concurrent renewal changes the comparison and remains untouched.
        if await grants_db.begin_expiry(
            guild_id, grant_id, user_id, role_id, created, deadline
        ):
            logger.warning(
                "Temporary grant %s spans a rejoin. Access unchanged. "
                "Open Roles → Diagnostics → Review timers.",
                grant_id,
            )
        return False
    if created >= deadline or await grants_db.still_expired(*scope) != timer:
        return False

    def authorized() -> bool:
        return (
            guild.me is not None
            and role_feasibility.evaluate_role(role, bot_member=guild.me).ok
        )

    def still_current() -> bool:
        cached = resources.resolve_member(guild, user_id)
        return (
            not guild.unavailable
            and member.joined_at == joined
            and cached is original
            and (cached is not None and role in cached.roles) == cached_before
            and (cached is None or getattr(cached, "joined_at", None) == joined)
            and resources.resolve_role(guild, role_id=role_id) is role
            and not legacy_blocked(guild_id)
        )

    if not still_current():
        return False
    if not authorized():
        if snapshot is not None:
            snapshot.denied += 1
        return False
    # A committed marker survives cancellation, process death, lost replies
    # and failed timer cleanup. A later holder may be a moderator regrant.
    if not await grants_db.begin_expiry(
        guild_id, grant_id, user_id, role_id, created, deadline
    ):
        return False
    if not still_current() or not authorized() or role not in member.roles:
        # Keep the marker after membership, role or authority changes.
        return False
    try:
        with single_expiry_send(
            lambda: still_current() and authorized() and role in member.roles
        ):
            await member.remove_roles(role, reason="Temporary role expired")
    except ExpiryStoppedError:
        logger.warning(
            "Stopped a stale or repeated removal for grant %s. Review required.",
            grant_id,
        )
        return False
    except discord.Forbidden:
        # Retain the same review path for refusals and transport failures.
        logger.warning(
            "role_grants: removal refused for role %s in guild %s, review required",
            role_id,
            guild_id,
        )
        return False
    except (*DISCORD_ERRORS, OSError):
        return False

    # Discord confirmed removal. Even if timer cleanup raises, the next
    # sweep may find an absent role and will never see this mutation.
    retired = False
    try:
        try:
            retired = await grants_db.delete_grant(grant_id, deadline)
        except Exception:
            # A lost DELETE acknowledgement is ambiguous. Retry only the
            # identical conditional cleanup inside this member turn, never
            # the Discord removal. A changed deadline must remain untouched.
            logger.warning(
                "Retrying conditional cleanup for temporary grant %s",
                grant_id,
                exc_info=True,
            )
            retired = await grants_db.delete_grant(grant_id, deadline)
        if not retired:
            logger.warning(
                "Could not confirm cleanup in guild %s. Check whether the "
                "timer changed during Discord removal or was already cleared.",
                guild_id,
            )
    finally:
        try:
            await _emit(
                guild_id,
                member_id=user_id,
                role_id=role_id,
                mutation_type="expire_temp_role",
                new_value=None
                if retired
                else "Role removed. Check timer cleanup before granting again.",
                actor_id=None,
                actor_type="system",
            )
        except Exception:
            logger.warning("Expiry audit failed for grant %s", grant_id)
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


@dataclass(frozen=True)
class Observation:
    """Trusted fresh authorization and membership for one exact producer event."""

    evidence: Evidence
    authorized: bool
    held: bool


@dataclass(frozen=True)
class Reservation:
    """Only the transaction creating pending receipts can return this value."""

    producers: tuple[Evidence, ...]
    deltas: tuple[Delta, ...]


class GrantLedger(Protocol):
    """Short transactions. Never keep a connection checked out for Discord I/O."""

    async def reserve(
        self,
        producers: tuple[Evidence, ...],
        held: tuple[bool, ...] | None,
        now: datetime,
    ) -> Reservation | str:
        """Burn refusals, compare replays, and plan the whole batch under lock."""
        ...

    async def pending(self, reservation: Reservation) -> bool:
        """Verify membership, exact receipts, revisions and pending state."""
        ...

    async def confirm(self, reservation: Reservation) -> bool:
        """Recheck the sealed batch and commit every source edit atomically."""
        ...


class GrantGateway(Protocol):
    """Trusted adapters must re-resolve actor, hierarchy, rule and join by ID."""

    async def observe(self, original: Evidence) -> Observation | None:
        """Read independently. Never derive source ownership from Discord."""
        ...

    async def apply(self, original: Evidence, delta: Delta) -> bool:
        """Apply once and return True only for an acknowledged exact operation."""
        ...


PendingCheck = Callable[[], Awaitable[bool]]


class RecheckingGateway:
    """Adapters with further asynchronous reads must propagate the final check."""

    async def apply(
        self, original: Evidence, delta: Delta, *, pending: PendingCheck | None = None
    ) -> bool:
        raise NotImplementedError


async def dispatch_once(
    gateway: GrantGateway,
    original: Evidence,
    delta: Delta,
    pending: PendingCheck | None,
) -> bool:
    """Check durable holds after the innermost read and before starting I/O.

    Terminal writers must check local authority synchronously. A hold arriving
    once their call starts can prevent settlement but cannot recall a request.
    """
    if isinstance(gateway, RecheckingGateway):
        return await gateway.apply(original, delta, pending=pending)
    if pending is not None and await pending() is not True:
        return False
    return await gateway.apply(original, delta)


def _manifest(producers: tuple[Evidence, ...]) -> GrantRequest:
    if type(producers) is not tuple or not 1 <= len(producers) <= 25:
        raise ValueError("Invalid producer count.")
    first = producers[0]
    if any(
        (p.event, p.actor_id, p.authority)
        != (first.event, first.actor_id, first.authority)
        for p in producers
    ):
        raise ValueError("One event and principal required.")
    if any(p.intent.source.kind is Kind.MENU for p in producers) and any(
        p.intent.source != first.intent.source
        or p.config_revision != first.config_revision
        for p in producers
    ):
        raise ValueError("A menu action requires a single menu and revision.")
    return GrantRequest(first.event, tuple(p.intent for p in producers))


async def coordinate_grants(
    producers: tuple[Evidence, ...],
    ledger: GrantLedger,
    gateway: GrantGateway,
    *,
    clock: Callable[[], datetime] = _utcnow,
) -> str:
    """Coordinate authenticated intake. Disabled until all live adapters are approved.

    Producer IDs and original evidence must be fixed durably before calling.
    Only a new reservation may cause HTTP. Interrupted operations stay pending
    for explicit proof, even when a later read matches the desired role list.
    """
    request = _manifest(producers)
    target = request.intents[0].target
    ordered = tuple(sorted(producers, key=lambda p: p.intent.target.role_id))
    return await _coordinate(
        target.guild_id, target.member_id, ordered, ledger, gateway, clock
    )


async def _observe_batch(
    producers: tuple[Evidence, ...],
    gateway: GrantGateway,
    clock: Callable[[], datetime],
) -> tuple[bool, ...] | None:
    readings = [await gateway.observe(p) for p in producers]
    now = clock()
    held = []
    for original, observation in zip(producers, readings, strict=True):
        if (
            observation is None
            or preflight(
                original,
                observation.evidence,
                authorized=observation.authorized,
                held=observation.held,
                now=now,
            )
            is None
        ):
            return None
        held.append(observation.held)
    return tuple(held)


@one_at_a_time
async def _coordinate(
    guild_id: int,
    user_id: int,
    producers: tuple[Evidence, ...],
    ledger: GrantLedger,
    gateway: GrantGateway,
    clock: Callable[[], datetime],
) -> str:
    if (guild_id, user_id) != (
        producers[0].intent.target.guild_id,
        producers[0].intent.target.member_id,
    ):
        return "blocked"
    before = await _observe_batch(producers, gateway, clock)
    reservation = await ledger.reserve(producers, before, clock())
    if isinstance(reservation, str):
        return reservation
    if (
        before is None
        or reservation.producers != producers
        or len(reservation.deltas) != len(producers)
        or any(not isinstance(change, Delta) for change in reservation.deltas)
    ):
        return "review"
    return await _dispatch(reservation, before, ledger, gateway, clock)


async def _dispatch(
    reservation: Reservation,
    before: tuple[bool, ...],
    ledger: GrantLedger,
    gateway: GrantGateway,
    clock: Callable[[], datetime],
) -> str:
    expected = list(before)
    producers = reservation.producers
    # Acquire all new access before releasing any old access. Never undo
    # a confirmed prefix of the batch based on a later role observation.
    order = sorted(
        range(len(producers)), key=lambda i: reservation.deltas[i] is Delta.REMOVE
    )
    for index in order:
        delta = reservation.deltas[index]
        if delta is Delta.KEEP:
            continue
        # Bracket the final external reads. The enrollment may have been
        # erased while checking an unchanged sibling or a renewed timer.
        if await ledger.pending(reservation) is not True:
            return "review"
        if await _observe_batch(producers, gateway, clock) != tuple(expected):
            return "review"
        if await ledger.pending(reservation) is not True:
            return "review"
        if isinstance(gateway, RecheckingGateway):
            accepted = await gateway.apply(
                producers[index], delta, pending=lambda: ledger.pending(reservation)
            )
        else:
            accepted = await gateway.apply(producers[index], delta)
        if accepted is not True:
            return "review"
        expected[index] = delta is Delta.ADD
    if await _observe_batch(producers, gateway, clock) != tuple(expected):
        return "review"
    return "confirmed" if await ledger.confirm(reservation) is True else "review"


__all__ = [
    "coordinate_grants",
    "SWEEP_MINUTES",
    "GrantUnavailableError",
    "grant_temp_role",
    "list_active_grants",
    "sweep_expired",
]

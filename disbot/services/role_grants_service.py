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
from datetime import datetime, timedelta, timezone

import discord

from core.runtime import resources
from utils.db import role_grants as grants_db
from utils.member_turns import one_at_a_time

logger = logging.getLogger("bot.services.role_grants")


def _utcnow() -> datetime:
    return datetime.now(tz=timezone.utc)


async def grant_temp_role(
    guild: discord.Guild,
    member: discord.Member,
    role: discord.Role,
    *,
    seconds: int,
    actor_id: int | None,
) -> datetime:
    """Give ``member`` ``role`` until ``now + seconds`` (audited). Returns the expiry.

    The caller is expected to have verified the role is manageable; a late
    ``Forbidden`` from :meth:`add_roles` propagates so the command surfaces it.
    """
    return await _grant(guild.id, member.id, member, role, seconds, actor_id)


@one_at_a_time
async def _grant(
    guild_id: int,
    user_id: int,
    member: discord.Member,
    role: discord.Role,
    seconds: int,
    actor_id: int | None,
) -> datetime:
    expires_at = _utcnow() + timedelta(seconds=seconds)
    await member.add_roles(role, reason="Temporary role")
    await grants_db.grant(
        guild_id,
        user_id,
        role.id,
        expires_at,
        granted_by=actor_id,
    )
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
            await grants_db.remove(guild_id, member_id, int(role_id))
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
) -> list[tuple[discord.Role, datetime]]:
    """A member's still-active temp grants as ``(role, expires_at)``, soonest first.

    Reads through :func:`utils.db.role_grants.list_for_member` (which returns every
    grant row for the member, oldest expiry first) and drops two kinds the caller
    should never be shown: a grant whose role has vanished from the guild, and an
    already-lapsed grant the periodic sweep has not yet collected — so the listing
    only ever names a role the member still effectively holds. Pure read: no
    mutation, no audit.
    """
    now = _utcnow()
    rows = await grants_db.list_for_member(guild.id, member_id)
    active: list[tuple[discord.Role, datetime]] = []
    for row in rows:
        expires_at = row["expires_at"]
        if expires_at <= now:
            continue
        role = resources.resolve_role(guild, role_id=int(row["role_id"]))
        if role is None:
            continue
        active.append((role, expires_at))
    return active


async def sweep_expired(guild: discord.Guild) -> int:
    """Remove every lapsed temp role in ``guild`` and drop its row.

    Returns the number of grants resolved. A role the bot can no longer manage
    (moved above it) is **kept** so a later sweep retries once hierarchy is
    fixed; a member/role that has gone away is cleaned up with no mutation.
    """
    now = _utcnow()
    expired = await grants_db.list_expired(guild.id, now)
    resolved = 0
    for row in expired:
        if await _expire(
            guild.id,
            int(row["member_id"]),
            guild,
            int(row["role_id"]),
            int(row["grant_id"]),
            now,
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
) -> bool:
    # The scan predates this turn. A renewal has the same grant_id, and
    # a deliberate self-pick can have removed the grant altogether.
    if not await grants_db.still_expired(guild_id, grant_id, cutoff):
        return False
    if guild.unavailable:
        return False
    member = resources.resolve_member(guild, user_id)
    role = resources.resolve_role(guild, role_id=role_id)
    if role is not None and member is None and not guild.chunked:
        return False
    if member is None or role is None or role not in member.roles:
        await grants_db.delete_grant(grant_id)
        return True
    try:
        await member.remove_roles(role, reason="Temporary role expired")
    except discord.Forbidden:
        logger.warning(
            "role_grants: cannot remove role %s in guild %s, will retry",
            role_id,
            guild_id,
        )
        return False
    except discord.HTTPException:
        return False

    await grants_db.delete_grant(grant_id)
    await _emit(
        guild_id,
        member_id=user_id,
        role_id=role_id,
        mutation_type="expire_temp_role",
        new_value=None,
        actor_id=None,
        actor_type="system",
    )
    return True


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


__all__ = ["grant_temp_role", "list_active_grants", "sweep_expired"]

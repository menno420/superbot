"""Dormant Q-0293 membership fence for source-specific grant gateways.

The trusted reader must look up the active enrollment by guild and member,
without accepting the producer's version as input. Neither the cache nor a
Discord role can establish source ownership. This module installs no writer.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

import discord

from core.runtime import resources
from core.runtime.permission_checks import member_has_perms_or_owner
from services.role_grant_policy import (
    Action,
    Authority,
    Delta,
    Evidence,
    _valid_evidence,
    preflight,
)
from services.role_grants_service import (
    GrantGateway,
    Observation,
    PendingCheck,
    RecheckingGateway,
    _utcnow,
    dispatch_once,
)
from utils.discord_retry import DISCORD_ERRORS
from utils.role_feasibility import evaluate_role


@dataclass(frozen=True)
class ActiveMembership:
    """Independent authenticated record, with no fallback for legacy grants."""

    guild_id: int
    member_id: int
    joined_at: datetime
    enrollment: UUID


def _same_join(value: object, expected: datetime) -> bool:
    if not isinstance(value, datetime) or value.utcoffset() is None:
        return False
    try:
        return value.astimezone(timezone.utc) == expected
    except (OverflowError, ValueError):
        return False


@dataclass(frozen=True)
class MembershipGateway(RecheckingGateway):
    """Wrap a trusted writer; retain its independent source and actor checks."""

    gateway: GrantGateway
    client: discord.Client
    read_active: Callable[[int, int], Awaitable[ActiveMembership | None]]
    clock: Callable[[], datetime] = _utcnow

    async def _active(self, original: Evidence) -> bool:
        step = original.intent
        target = step.target
        row = await self.read_active(target.guild_id, target.member_id)
        return (
            type(row) is ActiveMembership
            and type(row.guild_id) is int
            and row.guild_id == target.guild_id
            and type(row.member_id) is int
            and row.member_id == target.member_id
            and isinstance(row.enrollment, UUID)
            and row.enrollment == step.enrollment
            and _same_join(row.joined_at, target.joined_at)
        )

    def _role(self, original: Evidence, guild: discord.Guild) -> discord.Role | None:
        target = original.intent.target
        if (
            guild.unavailable
            or guild.id != target.guild_id
            or self.client.get_guild(target.guild_id) is not guild
        ):
            return None
        member = resources.resolve_member(guild, target.member_id)
        role = resources.resolve_role(guild, role_id=target.role_id)
        bot = guild.me
        if (
            member is None
            or member.guild is not guild
            or member.id != target.member_id
            or not _same_join(member.joined_at, target.joined_at)
            or role is None
            or role.guild is not guild
            or role.id != target.role_id
            or role.id == guild.id
            or bot is None
            or bot.guild is not guild
            or self.client.user is None
            or self.client.user.id != bot.id
            or bot.top_role is None
            or bot.top_role.guild is not guild
            or bot.guild_permissions.manage_roles is not True
        ):
            return None
        actor = None
        if original.authority is Authority.STAFF:
            actor = resources.resolve_member(guild, original.actor_id)
            if (
                actor is None
                or actor.guild is not guild
                or actor.id != original.actor_id
                or actor.top_role is None
                or actor.top_role.guild is not guild
                or not member_has_perms_or_owner(actor, manage_roles=True)
            ):
                return None
        return role if evaluate_role(role, bot_member=bot, actor=actor).ok else None

    async def observe(self, original: Evidence) -> Observation | None:
        """Bracket fresh Discord and source reads with both enrollment checks."""
        if type(original) is not Evidence or not _valid_evidence(original):
            return None
        target = original.intent.target
        guild = self.client.get_guild(target.guild_id)
        if guild is None:
            return None
        role = self._role(original, guild)
        if role is None or not await self._active(original):
            return None
        try:
            fresh = await guild.fetch_member(target.member_id)
        except (*DISCORD_ERRORS, OSError):
            return None
        if (
            fresh is None
            or fresh.id != target.member_id
            or fresh.guild is not guild
            or not _same_join(fresh.joined_at, target.joined_at)
            or self._role(original, guild) is not role
        ):
            return None
        # Freeze the REST observation before any more I/O. Cache lag alone
        # must not turn a remote absence into a grant or removal.
        observed = tuple(fresh.roles)
        if any(r.guild is not guild for r in observed):
            return None
        held = any(r.id == target.role_id for r in observed)
        current = await self.gateway.observe(original)
        if (
            type(current) is not Observation
            or current.held is not held
            or not await self._active(original)
            or self._role(original, guild) is not role
            or not _same_join(fresh.joined_at, target.joined_at)
            or preflight(
                original,
                current.evidence,
                authorized=current.authorized,
                held=held,
                now=self.clock(),
            )
            is None
        ):
            return None
        return current

    async def apply(
        self, original: Evidence, delta: Delta, *, pending: PendingCheck | None = None
    ) -> bool:
        """Repeat the evidence check after any wait for a pending receipt."""
        if delta is not Delta.ADD and delta is not Delta.REMOVE:
            return False
        current = await self.observe(original)
        if current is None:
            return False
        adding = original.intent.action in (Action.GRANT, Action.RESTORE)
        if adding is not (delta is Delta.ADD) or current.held is adding:
            return False
        guild = self.client.get_guild(original.intent.target.guild_id)
        if guild is None:
            return False
        role = self._role(original, guild)
        if role is None:
            return False

        async def still_current() -> bool:
            # The receipt lookup can yield to a rejoin or permission change.
            if pending is not None and await pending() is not True:
                return False
            return (
                self._role(original, guild) is role
                and preflight(
                    original,
                    current.evidence,
                    authorized=current.authorized,
                    held=current.held,
                    now=self.clock(),
                )
                is not None
            )

        return await dispatch_once(self.gateway, original, delta, still_current) is True

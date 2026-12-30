"""Authorization gate for all runtime actions.

This module is the single place where a runtime action (button press,
select-menu choice, modal submission) passes through governance before
executing.  It wraps governance_service.resolve_execution() with the
interaction's session context.

Cogs must NOT call governance_service directly for interaction handlers;
they call can_execute() here so that the authorization path is unified.

Public surface:
    can_execute(interaction, capability) → bool
    can_execute_ctx(ctx, capability) → bool        (prefix-command path)
    require_execution(interaction, capability) → None  (raises on denial)
"""

from __future__ import annotations

import logging

import discord

logger = logging.getLogger("bot.runtime.permissions")


async def can_execute(interaction: discord.Interaction, capability: str) -> bool:
    """Return True if the interaction's user may execute *capability*.

    This is the authoritative authorization check for all runtime actions.
    It delegates to the governance policy engine and logs denials.
    """
    from services import governance_service

    if not interaction.guild_id:
        # DM interactions have no guild-level governance — permit.
        return True

    ctx = governance_service.GovernanceContext.from_interaction(interaction)
    result = await governance_service.resolve_execution(ctx, capability)

    if not result.allowed:
        logger.debug(
            "Execution denied | user=%d | capability=%s | reason=%s",
            interaction.user.id,
            capability,
            result.reason,
        )

    return result.allowed


def member_access_snapshot(member: discord.Member) -> tuple[int, frozenset[int]]:
    """Copy the mutable Discord grants before an asynchronous policy check."""
    return member.guild_permissions.value, frozenset(role.id for role in member.roles)


async def can_reopen_moderation(
    interaction: discord.Interaction, capability: str, permission: str
) -> bool:
    """Check a private result against the current member, even after a slow read."""
    from core.runtime.guild_resources import resolve_member
    from core.runtime.permission_checks import member_has_perms_or_owner
    from services import governance_service

    guild = interaction.guild
    if guild is None or guild.id != interaction.guild_id or guild.unavailable:
        return False
    actor = resolve_member(guild, interaction.user.id)
    if actor is None:
        return False
    if member_has_perms_or_owner(actor, **{permission: True}):
        return True

    # Keep the interaction's channel policy, but discard its old member snapshot.
    ctx = governance_service.GovernanceContext.from_interaction(interaction)
    ctx.member = actor
    snapshot = member_access_snapshot(actor)
    ctx.role_ids = set(snapshot[1])
    result = await governance_service.resolve_execution(ctx, capability)
    current = resolve_member(guild, interaction.user.id)
    return (
        result.allowed
        and not guild.unavailable
        and current is not None
        and member_access_snapshot(current) == snapshot
    )


async def has_moderation_access(ctx, capability: str, permission: str) -> bool:
    """Shared prefix gate. The capability is an alternative to the native grant."""
    if ctx.guild is None:
        return False
    perms = getattr(ctx.author, "guild_permissions", None)
    if getattr(perms, permission, False):
        return True
    return await can_execute_ctx(ctx, capability)


async def can_execute_ctx(ctx, capability: str) -> bool:
    """Return True if the prefix-command invoker may execute *capability*.

    The :class:`~discord.ext.commands.Context` counterpart of
    :func:`can_execute`: prefix command checks resolve authority through the
    same governance seam as interaction handlers, so a configured-role grant
    (e.g. the moderator role, ADR-008) applies identically on both surfaces.

    Permits commands invoked outside a guild (no guild-level governance).
    """
    from services import governance_service

    if ctx.guild is None:
        return True

    gctx = governance_service.GovernanceContext.from_ctx(ctx)
    result = await governance_service.resolve_execution(gctx, capability)

    if not result.allowed:
        logger.debug(
            "Execution denied | user=%s | capability=%s | reason=%s",
            getattr(ctx.author, "id", None),
            capability,
            result.reason,
        )

    return result.allowed


async def require_execution(interaction: discord.Interaction, capability: str) -> None:
    """Assert that the interaction's user may execute *capability*.

    Sends an ephemeral error reply and raises PermissionError on denial so
    interaction handlers can short-circuit with a single ``await``.
    """
    if not await can_execute(interaction, capability):
        if not interaction.response.is_done():
            await interaction.response.send_message(
                "❌ You don't have permission to use this feature.",
                ephemeral=True,
            )
        raise PermissionError(
            f"Capability {capability!r} denied for user {interaction.user.id}",
        )

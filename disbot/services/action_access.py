"""Request-local prefix guidance. Never run callbacks or use this as a grant."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ActionAccess:
    eligible: bool | None
    available: bool | None
    reason: str
    explanation: str = ""

    @property
    def discoverable(self) -> bool:
        return self.eligible is True and (
            self.available is True or bool(self.explanation)
        )


async def resolve_action_access(
    bot: Any, member: Any, channel: Any, name: str, *, target: Any = None
) -> ActionAccess:
    """Check a public prefix route. Unknown evidence never enables a shortcut."""
    try:
        return await _resolve(bot, member, channel, name, target)
    except Exception:
        logger.debug("Action projection unavailable", exc_info=True)
        return ActionAccess(None, None, "unknown")


async def _resolve(
    bot: Any, member: Any, channel: Any, name: str, target: Any
) -> ActionAccess:
    from core.runtime import (
        command_access,
        command_descriptions,
        command_surface_ledger,
        guild_resources,
    )
    from core.runtime.permission_checks import member_has_perms_or_owner
    from core.runtime.ui_permissions import has_moderation_access
    from governance import GovernanceContext, action_in_scope, resolve_command_policy
    from services import command_reach, command_routing
    from services.help_overlay import get_guild_help_overlay
    from services.moderation_helpers import rank_refusal
    from utils.subsystem_registry import SUBSYSTEMS

    guild = channel.guild
    command = bot.get_command(name)
    if (
        guild is None
        or member.guild is not guild
        or guild_resources.resolve_member(guild, member.id) is not member
        or guild_resources.resolve_channel(guild, channel_id=channel.id) is not channel
        or bot.get_guild(guild.id) is not guild
        or command is None
        or command.qualified_name != name
        or not command.enabled
        or command_surface_ledger.is_command_hidden_from_help(command)
    ):
        return ActionAccess(None, None, "scope")
    feature = command_routing.feature_of_command(command)
    ctx = SimpleNamespace(
        guild=guild, channel=channel, author=member, bot=bot, command=command
    )
    gate = command_descriptions.moderation_gate(command)
    if feature == "moderation" and gate:
        eligible = await has_moderation_access(ctx, *gate)
    elif feature == "role" and name == "roles" and not command.checks:
        eligible = member_has_perms_or_owner(member, manage_roles=True)
    elif feature == "fishing" and name == "fish" and not command.checks:
        eligible = True
    else:
        return ActionAccess(None, None, "unsupported")
    if not eligible:
        return ActionAccess(False, False, "permission")

    overlay = await get_guild_help_overlay(guild.id)
    for kind, key in (
        ("subsystem", feature),
        ("hub", SUBSYSTEMS[feature].get("parent_hub")),
    ):
        row = overlay.get(kind, key) if key else None
        if row and row.display_hidden:
            return ActionAccess(True, False, "hidden")
    reach = await command_reach.reach_of(command, member, slash=False)
    ctx.works_everywhere = reach is not None
    admission = await command_access.from_message(ctx, name, bot=bot, reach=reach)
    if not (await command_access.preview_command_access(admission)).allowed:
        return ActionAccess(True, False, "admission")
    rules = await command_routing.get_rules(guild.id)
    place, category = (None, None) if reach else command_routing.place_of(channel)
    if command_routing.switched_off(
        rules,
        feature,
        channel_id=place,
        category_id=category,
        cog=type(command.cog).__name__,
    ):
        return ActionAccess(True, False, "routing")
    where = GovernanceContext.from_ctx(ctx)
    if name == "roles" and not await action_in_scope(where, "role", "manage_roles"):
        return ActionAccess(True, False, "role_scope")
    if not (await resolve_command_policy(where, name)).allowed:
        if gate and await action_in_scope(where, "moderation", gate[1]):
            return ActionAccess(
                True,
                False,
                "governance",
                "Your permission covers this action, but server policy blocks the typed command. Do not suggest running it.",
            )
        return ActionAccess(True, False, "governance")

    actor = channel.permissions_for(member)
    me = guild.me
    own = channel.permissions_for(me)
    if not (
        actor.view_channel
        and actor.send_messages
        and own.view_channel
        and own.send_messages
        and own.embed_links
    ):
        return ActionAccess(True, False, "channel_permissions")
    if name == "roles" and not me.guild_permissions.manage_roles:
        return ActionAccess(True, False, "bot_roles")
    if name in {"ban", "kick", "unban", "timeout"} and gate:
        if not getattr(me.guild_permissions, gate[1], False):
            return ActionAccess(True, False, "bot_moderation")
    if name in {"ban", "kick", "timeout", "warn"} and gate:
        if target is None:
            return ActionAccess(
                True,
                None,
                "target_required",
                "Eligibility only. Check the target and both role hierarchies before acting.",
            )
        if (
            target.guild is not guild
            or guild_resources.resolve_member(guild, target.id) is not target
            or target.id == guild.owner_id
            or rank_refusal(guild, member, target)
        ):
            return ActionAccess(True, False, "hierarchy")
    return ActionAccess(True, True, "place_allowed")

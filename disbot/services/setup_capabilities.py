"""Cache-only Discord feasibility. This never authorizes a person or enables a feature.

Resolve again for every refresh and before use. Guild permissions govern creation
with initial overwrites. For existing channels use the effective permissions there,
even when the guild role alone would give a different answer.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any

import discord

from utils.role_feasibility import ABOVE_BOT, evaluate_role, is_below

if TYPE_CHECKING:
    from collections.abc import Iterable


class Action(str, Enum):
    VOICE = "voice"
    VIEW = "view"
    POST = "post"
    EMBED = "embed"
    FILE = "file"
    HISTORY = "history"
    REACT = "react"
    PUBLIC_THREAD = "public_thread"
    PRIVATE_THREAD = "private_thread"
    MANAGE_THREADS = "manage_threads"
    CLEANUP = "cleanup"
    PRIVATE_LOG = "private_log"
    CREATE_CHANNEL = "create_channel"
    CREATE_ROLE = "create_role"
    MANAGE_ROLE = "manage_role"
    WORKSPACE = "workspace"
    CREATE_LOG = "create_log"
    TICKET = "ticket"
    TIMEOUT = "timeout"
    KICK = "kick"
    BAN = "ban"


class Status(str, Enum):
    AVAILABLE = "available"
    MISSING = "missing"
    OVERRIDE = "override"
    HIERARCHY = "hierarchy"
    UNKNOWN = "unknown"
    RESTRICTED = "restricted"
    UNCONFIGURED = "unconfigured"


@dataclass(frozen=True)
class Capability:
    action: Action
    status: Status
    required: tuple[str, ...]
    reason: str
    missing: tuple[str, ...] = ()

    @property
    def available(self) -> bool:
        return self.status is Status.AVAILABLE


_POST = ("view_channel", "send_messages")
_EMBED = (*_POST, "embed_links")
_WORKSPACE = ("manage_channels", *_EMBED, "read_message_history")
_CHANNEL = {
    Action.VOICE: ("view_channel", "connect"),
    Action.VIEW: ("view_channel",),
    Action.POST: _POST,
    Action.EMBED: _EMBED,
    Action.FILE: (*_POST, "attach_files"),
    Action.HISTORY: ("view_channel", "read_message_history"),
    Action.REACT: ("view_channel", "read_message_history", "add_reactions"),
    Action.PUBLIC_THREAD: (
        "view_channel",
        "create_public_threads",
        "send_messages_in_threads",
    ),
    Action.PRIVATE_THREAD: (
        "view_channel",
        "create_private_threads",
        "send_messages_in_threads",
    ),
    Action.MANAGE_THREADS: ("view_channel", "manage_threads"),
    Action.CLEANUP: ("view_channel", "manage_messages"),
    Action.PRIVATE_LOG: _EMBED,
}
# The overwrite templates in setup_channel, channel_privacy and ticket_mutation
# grant these bits at creation. Never request Manage Roles to bind a channel.
_GUILD = {
    Action.CREATE_CHANNEL: ("manage_channels",),
    Action.CREATE_ROLE: ("manage_roles",),
    Action.MANAGE_ROLE: ("manage_roles",),
    Action.WORKSPACE: _WORKSPACE,
    Action.CREATE_LOG: (*_WORKSPACE, "attach_files"),
    Action.TICKET: (*_WORKSPACE, "attach_files"),
    Action.TIMEOUT: ("moderate_members",),
    Action.KICK: ("kick_members",),
    Action.BAN: ("ban_members",),
}


def private_channel(
    guild: discord.Guild,
    channel: Any,
    staff_roles: Iterable[discord.Role] = (),
    *,
    allowed_members: Iterable[int] = (),
) -> bool:
    """Prove the destination is private to the configured group, including on cache errors."""
    try:
        return channel.guild.id == guild.id and _private(
            guild, channel, staff_roles, allowed_members
        )
    except (
        AttributeError,
        TypeError,
        ValueError,
        LookupError,
        discord.DiscordException,
    ):
        return False


def _private(
    guild: discord.Guild,
    channel: Any,
    staff_roles: Iterable[discord.Role],
    allowed_members: Iterable[int],
) -> bool:
    """Unresolved targets, public channels and unknown grants never qualify."""
    allowed = {guild.me.id, guild.owner_id, *allowed_members}
    allowed.update(
        r.id for r in staff_roles if r.guild.id == guild.id and r.id != guild.id
    )
    if channel.permissions_for(guild.default_role).view_channel is not False:
        return False
    if channel.overwrites_for(guild.default_role).view_channel is not False:
        return False
    for target, overwrite in channel.overwrites.items():
        if overwrite.view_channel is not True or target.id in allowed:
            continue
        perms = getattr(target, "guild_permissions", None) or getattr(
            target, "permissions", None
        )
        if getattr(perms, "administrator", None) is not True:
            return False
    return True


def public_channel(guild: discord.Guild, channel: Any) -> bool:
    """Prove that every member can see a channel. What can't be checked is not public.

    A channel in a hidden category counts as hidden, also when it opens itself up.
    """
    try:
        everyone = guild.default_role
        if channel.guild.id != guild.id or channel.is_nsfw() is not False:
            return False
        if channel.category_id is not None:
            category = channel.category
            if (
                category is None
                or category.permissions_for(everyone).view_channel is not True
            ):
                return False
        return channel.permissions_for(everyone).view_channel is True
    except (
        AttributeError,
        TypeError,
        ValueError,
        LookupError,
        discord.DiscordException,
    ):
        return False


def can_clean_up_anywhere(guild: discord.Guild) -> bool:
    """Starter sets need one usable channel. This does not imply server-wide coverage."""
    return any(
        assess(Action.CLEANUP, guild, channel=channel).available
        for channel in guild.text_channels
    )


def assess(
    action: Action,
    guild: discord.Guild,
    *,
    channel: Any = None,
    role: discord.Role | None = None,
    member: discord.Member | None = None,
    staff_roles: Iterable[discord.Role] = (),
) -> Capability:
    """Check one action. No target on moderation means *guild permission only*."""
    scoped = action in _CHANNEL
    required = _CHANNEL[action] if scoped else _GUILD[action]

    def blocked(
        status: Status, message: str, missing: tuple[str, ...] = ()
    ) -> Capability:
        return Capability(action, status, required, message, missing)

    try:
        me = guild.me
        if me is None or getattr(guild, "unavailable", False) is True:
            return blocked(Status.UNKNOWN, "Bot details are unavailable. Check again.")
        base = me.guild_permissions
        effective = base
        if scoped:
            if channel is None:
                return blocked(Status.UNCONFIGURED, "Select a channel first.")
            if channel.guild.id != guild.id:
                return blocked(Status.RESTRICTED, "Choose a channel in this server.")
            if isinstance(channel, discord.Thread):
                if action in (
                    Action.PRIVATE_LOG,
                    Action.PUBLIC_THREAD,
                    Action.PRIVATE_THREAD,
                ):
                    return blocked(
                        Status.RESTRICTED, "Choose a text channel instead of a thread."
                    )
                if channel.is_private() and channel.me is None:
                    return blocked(Status.UNKNOWN, "Check private thread membership.")
                if "send_messages" in required:
                    if channel.archived or channel.locked:
                        return blocked(Status.RESTRICTED, "Choose an open thread.")
                    required = tuple(
                        "send_messages_in_threads" if p == "send_messages" else p
                        for p in required
                    )
            effective = channel.permissions_for(me)
        if effective is None or base is None:
            return blocked(Status.UNKNOWN, "Permissions are unavailable. Check again.")
        if base.administrator is not True:
            missing = tuple(p for p in required if getattr(effective, p) is not True)
            if missing:
                override = scoped and any(getattr(base, p) is True for p in missing)
                return blocked(
                    Status.OVERRIDE if override else Status.MISSING,
                    "Check this channel's overrides or choose another channel."
                    if override
                    else "Check access for this action or skip it.",
                    missing,
                )
        if action is Action.PRIVATE_LOG and not private_channel(
            guild, channel, staff_roles
        ):
            return blocked(
                Status.RESTRICTED,
                "Choose a private staff channel. Deny View Channel to @everyone and remove non-staff grants.",
            )
        if action is Action.MANAGE_ROLE:
            if role is None:
                return blocked(Status.UNCONFIGURED, "Choose a role first.")
            if role.guild.id != guild.id or role.id == guild.id:
                return blocked(Status.RESTRICTED, "Choose a named role in this server.")
            if me.top_role is None:
                return blocked(Status.UNKNOWN, "Check the bot's role position.")
            verdict = evaluate_role(role, bot_member=me)
            if not verdict.ok:
                return blocked(
                    Status.HIERARCHY
                    if verdict.code == ABOVE_BOT
                    else Status.RESTRICTED,
                    verdict.reason,
                )
        if member is not None and action in (Action.KICK, Action.BAN, Action.TIMEOUT):
            if member.guild.id != guild.id or member.id in (guild.owner_id, me.id):
                return blocked(Status.RESTRICTED, "This member cannot be targeted.")
            if action is Action.TIMEOUT and (
                member.guild_permissions.administrator or member.bot
            ):
                return blocked(
                    Status.RESTRICTED, "Administrators and bots cannot be timed out."
                )
            if member.top_role is None or me.top_role is None:
                return blocked(Status.UNKNOWN, "Role positions are unavailable.")
            if not is_below(member.top_role, me.top_role):
                return blocked(
                    Status.HIERARCHY, "The target must be below my highest role."
                )
    except (
        AttributeError,
        TypeError,
        ValueError,
        LookupError,
        discord.DiscordException,
    ):
        return blocked(Status.UNKNOWN, "Could not verify access. Check again.")
    return Capability(action, Status.AVAILABLE, required, "Access checked.")


def embed_post_problem(guild: discord.Guild, channel: Any) -> str | None:
    """Explain why a shared card cannot be posted before reserving its activity."""
    from services.setup_permission_guide import PERMISSIONS

    if isinstance(channel, discord.ForumChannel):
        return "Choose an open forum post or a text channel."
    access = assess(Action.EMBED, guild, channel=channel)
    if access.available:
        return None
    if access.missing:
        names = ", ".join(PERMISSIONS[key].name for key in access.missing)
        return f"I need {names} to post the card here. Try another channel."
    return access.reason

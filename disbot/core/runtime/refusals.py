"""One plain answer when a command is refused.

discord.py raises a ``CheckFailure`` for every refusal: a missing permission, a
command only the bot's owner may run, a server command typed in a private message.
The person who typed it must always get an answer. A gate that already answered
(command access, a feature that is off here) calls :func:`mark_answered`, so
nobody gets two.
"""

from __future__ import annotations

from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

_MARK = "refusal_answered"

_PERMISSION_NAMES = {
    "administrator": "Administrator",
    "manage_guild": "Manage Server",
    "moderate_members": "Timeout Members",
}


def permission_names(permissions: list[str]) -> str:
    """The permissions as Discord's own settings screen calls them."""
    return ", ".join(
        f"**{_PERMISSION_NAMES.get(name, name.replace('_', ' ').title())}**"
        for name in permissions
    )


def mark_answered(source: Any) -> None:
    """Remember that ``source`` (a Context or Interaction) needs no further answer."""
    extras = getattr(source, "extras", None)
    if isinstance(extras, dict):
        extras[_MARK] = True
    else:
        setattr(source, _MARK, True)


def is_answered(source: Any) -> bool:
    extras = getattr(source, "extras", None)
    if isinstance(extras, dict):
        return bool(extras.get(_MARK))
    return getattr(source, _MARK, False) is True


# What a reply normally needs, in the order a person would fix it.
_CHANNEL_BASICS = (
    "view_channel",
    "send_messages",
    "embed_links",
    "attach_files",
    "read_message_history",
)


def missing_in_channel(channel: Any, me: Any) -> list[str]:
    """The everyday permissions the bot lacks in ``channel`` (empty if unknown)."""
    if channel is None or me is None or not hasattr(channel, "permissions_for"):
        return []
    permissions = channel.permissions_for(me)
    wanted = list(_CHANNEL_BASICS)
    if isinstance(channel, discord.Thread):
        wanted[1] = "send_messages_in_threads"
    return [name for name in wanted if getattr(permissions, name, True) is False]


def forbidden_text(channel: Any, me: Any) -> str:
    """Say what to fix after Discord refused one of the bot's own actions.

    Earlier steps may already have happened, so this never says "nothing changed".
    """
    missing = missing_in_channel(channel, me)
    if missing:
        cause = (
            f"In this channel I'm missing {permission_names(missing)}. A server "
            "admin can allow it in this channel's permission settings."
        )
    else:
        cause = (
            "I'm missing a permission for this, or that member or role is above "
            "my highest role. A server admin can check my role in Server Settings."
        )
    return (
        f"⚠️ Discord wouldn't let me finish that. {cause} Check what happened "
        "before trying again."
    )


def refusal_text(error: Exception) -> str:
    """Say why a check refused, in plain words."""
    if isinstance(
        error, (commands.MissingPermissions, app_commands.MissingPermissions)
    ):
        names = permission_names(error.missing_permissions)
        return f"❌ That is for staff. You need this permission: {names}."
    if isinstance(
        error,
        (commands.BotMissingPermissions, app_commands.BotMissingPermissions),
    ):
        names = permission_names(error.missing_permissions)
        return f"❌ I can't do that yet. I need this permission: {names}."
    if isinstance(error, commands.NotOwner):
        return "❌ Only the person who runs this bot can use that command."
    if isinstance(error, (commands.NoPrivateMessage, app_commands.NoPrivateMessage)):
        return "❌ That command only works in a server."
    return "❌ You can't use that command."


__all__ = [
    "forbidden_text",
    "is_answered",
    "mark_answered",
    "missing_in_channel",
    "permission_names",
    "refusal_text",
]

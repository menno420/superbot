"""One plain answer when a command is refused.

discord.py raises a ``CheckFailure`` for every refusal: a missing permission, a
command only the bot's owner may run, a server command typed in a private message.
The person who typed it must always get an answer. A gate that already answered
(command access, a feature that is off here) calls :func:`mark_answered`, so
nobody gets two.
"""

from __future__ import annotations

from typing import Any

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


__all__ = ["is_answered", "mark_answered", "permission_names", "refusal_text"]

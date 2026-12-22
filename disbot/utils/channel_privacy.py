"""Channel privacy helpers — who can read a channel, and may content flow there.

Two privacy guarantees the logging layer relies on (owner-directed privacy fix,
2026-12-20 — a fresh-server test showed a locked channel's edit copied verbatim
into a log channel every member could read, and a moderation log readable by
``@everyone``):

* **Content containment** — :func:`content_may_flow` answers "if I copy a
  message from *source* into *destination*, can anyone read it there who could
  not read it where it was written?"  Message logs redact the content when the
  answer is no.
* **Private by default** — :func:`staff_only_overwrites` is the permission
  template every bot-created log channel gets (``@everyone`` cannot view; the
  bot and the configured staff roles can), and :func:`public_log_warning` is
  the one sentence every surface shows when an *existing* log channel is
  readable by ``@everyone``.

Pure helpers over discord.py objects (no DB, no services) so ``utils/`` stays
at the bottom of the layer stack.  Every check **fails closed**: when a
permission cannot be computed the answer is "private / do not copy".
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Any

import discord

logger = logging.getLogger("bot.utils.channel_privacy")


def _perm_source(channel: Any) -> Any:
    """Return the channel whose overwrites govern *channel*'s visibility.

    A public thread inherits its parent's visibility; a forum post likewise.
    """
    if isinstance(channel, discord.Thread):
        return channel.parent
    return channel


def _is_private_thread(channel: Any) -> bool:
    return isinstance(channel, discord.Thread) and (
        getattr(channel, "type", None) == discord.ChannelType.private_thread
    )


def is_visible_to_everyone(channel: Any) -> bool:
    """True when the guild's ``@everyone`` role can view *channel*.

    Fails closed (returns ``False`` = "treat as private") when the channel or
    its guild cannot be inspected.  A private thread is never public.
    """
    if _is_private_thread(channel):
        return False
    base = _perm_source(channel)
    guild = getattr(base, "guild", None)
    if base is None or guild is None:
        return False
    try:
        return bool(base.permissions_for(guild.default_role).view_channel)
    except Exception:  # noqa: BLE001 — fail closed
        logger.debug("channel_privacy: could not read @everyone perms", exc_info=True)
        return False


def _has_left(guild: Any, target: Any) -> bool:
    """True when an overwrite is for someone who is no longer in the server.

    Discord keeps such overwrites. Once every member is cached (``chunked``), a
    member overwrite with no member behind it can only be one of those.
    """
    return (
        getattr(target, "type", None) in (discord.User, discord.Member)
        and getattr(guild, "chunked", False) is True
    )


def content_may_flow(source: Any, destination: Any) -> bool:
    """True when copying content from *source* into *destination* exposes it
    to nobody new.

    Three sweeps, any failure → ``False`` (redact):

    1. every role (``@everyone`` included) that can view *destination* on its
       own must also be able to view *source* on its own;
    2. every member a *source* overwrite singles out — members of a role the
       source explicitly denies, and member-specific source overwrites — must
       not see *destination* without seeing *source* (a role-level deny beats
       an ``@everyone``-level allow, which sweep 1 cannot see);
    3. every member-specific *destination* overwrite likewise.

    There is deliberately no "public source" shortcut: a channel ``@everyone``
    can read may still deny a role.  A private thread never flows (its
    membership is per-user and not expressible as overwrites).  Unknown
    channels, uncached overwrite targets, or any error fail closed.
    """
    if source is None or destination is None:
        return False
    if _is_private_thread(source):
        return False
    src = _perm_source(source)
    guild = getattr(destination, "guild", None)
    if src is None or guild is None:
        return False

    def _leaks(obj: Any) -> bool:
        return bool(
            destination.permissions_for(obj).view_channel
            and not src.permissions_for(obj).view_channel,
        )

    try:
        for role in getattr(guild, "roles", ()) or ():
            if _leaks(role):
                return False
        members: dict[int, Any] = {}
        for owner, overwrites in (
            (src, getattr(src, "overwrites", {}) or {}),
            (destination, getattr(destination, "overwrites", {}) or {}),
        ):
            for target, overwrite in overwrites.items():
                if isinstance(target, discord.Role):
                    if (
                        owner is src
                        and getattr(overwrite, "view_channel", None) is False
                    ):
                        for member in getattr(target, "members", ()) or ():
                            members[id(member)] = member
                    continue
                if not isinstance(target, discord.Member):
                    if _has_left(guild, target):
                        continue
                    return False  # uncached member overwrite — cannot verify
                members[id(target)] = target
        for member in members.values():
            if _leaks(member):
                return False
    except Exception:  # noqa: BLE001 — fail closed
        logger.debug("channel_privacy: containment check failed", exc_info=True)
        return False
    return True


def staff_only_overwrites(
    guild: discord.Guild,
    staff_roles: Iterable[discord.Role] = (),
) -> dict[Any, discord.PermissionOverwrite]:
    """The permission template for a bot-created log channel.

    ``@everyone`` cannot view it; the bot can view and post embeds; each
    staff role can read it (read-only — a log is a record, not a chat).
    Server administrators see it regardless of overwrites.
    """
    overwrites: dict[Any, discord.PermissionOverwrite] = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
    }
    me = getattr(guild, "me", None)
    if me is not None:
        overwrites[me] = discord.PermissionOverwrite(
            view_channel=True,
            send_messages=True,
            embed_links=True,
            attach_files=True,
            read_message_history=True,
        )
    for role in staff_roles:
        if role is None or role == guild.default_role:
            continue
        overwrites[role] = discord.PermissionOverwrite(
            view_channel=True,
            read_message_history=True,
            send_messages=False,
        )
    return overwrites


# How to make a channel staff-only, in the words of the Discord client.  The
# Windows/desktop client hides @everyone under "Advanced permissions" (re-test
# 2026-12-21), so the steps name it.
MAKE_STAFF_ONLY_STEPS = (
    "Edit Channel → Permissions → Advanced permissions → @everyone → View Channel ✗"
)

PUBLIC_LOG_WARNING = (
    "⚠️ {mention} can be read by **everyone** in the server. Log and alert "
    "channels show member names, moderation reasons and edited/deleted messages — "
    "pick a "
    "staff-only channel, or make this one staff-only (" + MAKE_STAFF_ONLY_STEPS + ")."
)


PUBLIC_TRANSCRIPT_WARNING = (
    "⚠️ {mention} can be read by **everyone** in the server. A transcript is the "
    "whole private ticket: every message in it, and who opened it. Pick a "
    "staff-only channel, or make this one staff-only (" + MAKE_STAFF_ONLY_STEPS + ")."
)


def is_log_destination(subsystem: str, binding_name: str) -> bool:
    """True for a channel slot that receives text only staff should read.

    Every Server Logging slot, plus any other feature's ``*log*``,
    ``*transcript*`` or ``*alert*`` slot (economy log, AI audit log, ticket
    transcripts, security alerts).  A slot named ``public_*`` is public on
    purpose and is never flagged.
    """
    name = str(binding_name or "").lower()
    if name.startswith("public_"):
        return False
    return subsystem == "logging" or any(
        word in name for word in ("log", "transcript", "alert")
    )


def _public_warning(channel: Any, template: str) -> str | None:
    if channel is None or not is_visible_to_everyone(channel):
        return None
    mention = getattr(channel, "mention", None) or f"#{getattr(channel, 'name', '?')}"
    return template.format(mention=mention)


def public_log_warning(channel: Any) -> str | None:
    """The warning line for a log channel ``@everyone`` can read, else ``None``."""
    return _public_warning(channel, PUBLIC_LOG_WARNING)


def public_transcript_warning(channel: Any) -> str | None:
    """:func:`public_log_warning` for a ticket transcript channel.

    Its own wording because the stakes differ: a transcript copies a whole
    private conversation, not an event line.
    """
    return _public_warning(channel, PUBLIC_TRANSCRIPT_WARNING)


__all__ = [
    "MAKE_STAFF_ONLY_STEPS",
    "PUBLIC_LOG_WARNING",
    "PUBLIC_TRANSCRIPT_WARNING",
    "is_log_destination",
    "content_may_flow",
    "is_visible_to_everyone",
    "public_log_warning",
    "public_transcript_warning",
    "staff_only_overwrites",
]

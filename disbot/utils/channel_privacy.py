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


def content_may_flow(source: Any, destination: Any) -> bool:
    """True when copying content from *source* into *destination* exposes it
    to nobody new.

    The rule: every role (``@everyone`` included) and every member with a
    member-specific overwrite that can view *destination* must also be able to
    view *source*.  A public source can flow anywhere.  A private thread never
    flows (its membership is per-user and not expressible as overwrites).
    Unknown sources/destinations, uncached overwrite targets, or any error →
    ``False`` (redact).
    """
    if source is None or destination is None:
        return False
    if _is_private_thread(source):
        return False
    if is_visible_to_everyone(source):
        return True
    src = _perm_source(source)
    guild = getattr(destination, "guild", None)
    if src is None or guild is None:
        return False
    try:
        for role in getattr(guild, "roles", ()) or ():
            if (
                destination.permissions_for(role).view_channel
                and not src.permissions_for(role).view_channel
            ):
                return False
        overwrites = getattr(destination, "overwrites", {}) or {}
        for target in overwrites:
            if isinstance(target, discord.Role):
                continue  # covered by the role sweep above
            if not isinstance(target, discord.Member):
                return False  # uncached member overwrite — cannot verify
            if (
                destination.permissions_for(target).view_channel
                and not src.permissions_for(target).view_channel
            ):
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


PUBLIC_LOG_WARNING = (
    "⚠️ {mention} can be read by **everyone** in the server. Log channels show "
    "member names, moderation reasons and edited/deleted messages — make it "
    "staff-only (Channel settings → Permissions → @everyone → View Channel ✗)."
)


def public_log_warning(channel: Any) -> str | None:
    """The warning line for a log channel ``@everyone`` can read, else ``None``."""
    if channel is None or not is_visible_to_everyone(channel):
        return None
    mention = getattr(channel, "mention", None) or f"#{getattr(channel, 'name', '?')}"
    return PUBLIC_LOG_WARNING.format(mention=mention)


__all__ = [
    "PUBLIC_LOG_WARNING",
    "content_may_flow",
    "is_visible_to_everyone",
    "public_log_warning",
    "staff_only_overwrites",
]

from __future__ import annotations

import re

import discord

# NOTE: ``from core.runtime import resources`` deliberately omitted at
# module scope.  ``core/runtime/__init__.py`` imports
# ``core.runtime.bindings`` (Phase 2b), which imports
# ``core.resources.discovery``, which imports this module for
# :func:`normalize_name`.  A top-level dependency on ``core.runtime``
# here re-enters that partially-initialised package and crashes startup
# with ``ImportError: cannot import name 'resources'``.  Each consumer
# of the resolver primitives imports them locally instead.


def _parse_member(guild: discord.Guild, text: str) -> discord.Member | None:
    """Resolve a member from a mention, ID, or username/display-name string.

    A typed ``@John`` counts as ``John``. Capitals only matter when several members
    would match otherwise: then nobody is returned, never a guess.
    """
    from core.runtime import guild_resources

    text = text.strip()
    mention_match = re.match(r"<@!?(\d+)>", text)
    if mention_match:
        return guild_resources.resolve_member(guild, mention_match.group(1))
    if text.isdigit():
        return guild_resources.resolve_member(guild, text)
    bare = text.removeprefix("@").strip()
    if not bare:
        return None
    for spelled in (text, bare):
        for m in guild.members:
            if spelled in (m.name, m.display_name):
                return m
    wanted = bare.casefold()
    alike = [
        m
        for m in guild.members
        if wanted in (m.name.casefold(), m.display_name.casefold())
    ]
    return alike[0] if len(alike) == 1 else None


_CUSTOM_EMOJI_RE = re.compile(r"<a?:(\w+):(\d+)>")


def safe_select_emoji(
    value: str | discord.PartialEmoji | None,
) -> str | discord.PartialEmoji | None:
    """Return a valid SelectOption emoji or None if the value cannot be used.

    Handles unicode emoji strings, <:name:id> custom emoji, and PartialEmoji
    objects. Rejects plain ASCII characters that Discord rejects.
    """
    if value is None:
        return None
    if isinstance(value, discord.PartialEmoji):
        return value
    if not isinstance(value, str) or not value.strip():
        return None
    stripped = value.strip()
    m = _CUSTOM_EMOJI_RE.match(stripped)
    if m:
        animated = stripped.startswith("<a:")
        return discord.PartialEmoji(
            name=m.group(1),
            id=int(m.group(2)),
            animated=animated,
        )
    # Reject single plain ASCII characters (e.g. "#") — not valid Discord emoji
    if len(stripped) == 1 and ord(stripped) < 128:
        return None
    return stripped


def normalize_name(name: str) -> str:
    """Normalize a name to lowercase with no spaces or underscores for consistent role matching."""
    return name.lower().replace(" ", "").replace("_", "")

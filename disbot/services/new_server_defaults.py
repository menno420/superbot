"""What SuperBot switches on for a server it has never been in (Q-0278).

A default in a ``SettingSpec`` reaches every server that never touched the setting.
These features would surprise a running server (its log channel would suddenly fill
with joins and role changes), so they are written once, when the bot joins, and only
where nothing is stored yet. Nothing posts until the server picks a channel.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("bot.services.new_server_defaults")

# ``(subsystem, setting name)``, all switched on. Voice logs (very busy) and message
# logs (staff can read deleted messages) are left out on purpose.
STARTER_SETTINGS: tuple[tuple[str, str], ...] = (
    ("welcome", "leave_enabled"),
    ("logging", "enabled"),
    ("logging", "members_enabled"),
    ("logging", "roles_enabled"),
    ("logging", "moderation_enabled"),
    ("logging", "channels_enabled"),
    ("logging", "server_enabled"),
)


async def apply(guild: Any) -> int:
    """Switch the starter features on for ``guild``; return how many were written.

    A setting with a stored value keeps it: a server that invites the bot back gets
    its own earlier choice. One failure never stops the others or the join itself.
    """
    from services.settings_mutation import SettingsMutationPipeline
    from services.settings_resolution import resolve_setting

    written = 0
    for subsystem, name in STARTER_SETTINGS:
        try:
            current = await resolve_setting(
                guild.id,
                subsystem,
                name,
                include_global=False,
            )
            if current is None or current.provenance != "default":
                continue
            await SettingsMutationPipeline().set_value(
                guild,
                subsystem,
                name,
                True,
                None,
                actor_type="system",
            )
            written += 1
        except Exception:
            logger.exception(
                "new_server_defaults: %s.%s failed for guild=%s",
                subsystem,
                name,
                guild.id,
            )
    return written


__all__ = ["STARTER_SETTINGS", "apply"]

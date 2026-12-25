"""Show a new value on the settings page it was changed from.

Every editor (switch, number, text, channel, role, reset) calls this after saving.
The page gets fresh menus as well: Discord does not send a press on the option that
is already chosen, so a switch could be used once and not be put back.
"""

from __future__ import annotations

import logging
from typing import Any, Protocol

import discord

logger = logging.getLogger("bot.views.settings.refresh")


class Panel(Protocol):
    """A message, or :class:`core.runtime.interaction_helpers.SourcePanel`."""

    async def edit(self, **kwargs: Any) -> Any: ...


async def refresh_parent(
    interaction: discord.Interaction,
    subsystem: str,
    parent_message: Panel | None,
) -> None:
    """Redraw the page. The change itself is saved: a failure is only logged."""
    if parent_message is None:
        return
    try:
        from views.settings.subsystem_view import (
            SubsystemSettingsView,
            build_subsystem_embed,
        )

        embed = await build_subsystem_embed(interaction, subsystem)
        view = SubsystemSettingsView(interaction.user, subsystem)
        await parent_message.edit(embed=embed, view=view)
    except Exception:  # noqa: BLE001 — the member already has the confirmation
        logger.warning("settings page %s was not redrawn", subsystem, exc_info=True)


__all__ = ["Panel", "refresh_parent"]

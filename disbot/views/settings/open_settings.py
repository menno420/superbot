"""Open a feature's ``!settings`` page from that feature's own panel.

Five features (automod, counters, image moderation, security, welcome)
have no bespoke config panel: their settings ARE the ``!settings`` page.
Their commands and Help entries showed a read-only summary whose footer
said "Configure in !settings → X" — and ``!settings → X → Open Panel``
led back to that same summary, so an owner went round in a circle
(2026-12-20 fresh-server test).

This module gives those summaries a **⚙️ Change settings** button that
opens the feature's editable settings page directly (ephemeral, admins
only), and the Settings page stops offering an "Open Panel" button that
would only lead back to the summary (see ``SETTINGS_NATIVE_SUBSYSTEMS``).
"""

from __future__ import annotations

import logging

import discord

from views.base import HubView, interaction_is_admin

logger = logging.getLogger("bot")

# Subsystems whose configuration lives entirely in their !settings page.
SETTINGS_NATIVE_SUBSYSTEMS: frozenset[str] = frozenset(
    {"automod", "counters", "image_moderation", "security", "welcome"},
)

CHANGE_SETTINGS_LABEL = "⚙️ Change settings"

# Same kill switch as ``cogs.settings_cog`` (``!settings`` and its Help entry);
# a test pins the two names together.
SETTINGS_MANAGER_FLAG = "settings.manager_cog.enabled"


async def settings_manager_enabled(guild_id: int) -> bool:
    """The Settings Manager kill switch — closed if the flag can't be read."""
    try:
        from core.runtime import feature_flags

        return await feature_flags.is_enabled(SETTINGS_MANAGER_FLAG, guild_id)
    except Exception:  # noqa: BLE001 — fail closed, like SettingsCog
        logger.warning(
            "open_settings: flag check failed; treating as off", exc_info=True
        )
        return False


async def build_settings_page(
    interaction: discord.Interaction,
    subsystem: str,
) -> tuple[discord.Embed, discord.ui.View]:
    """The editable ``!settings`` page for ``subsystem``."""
    from views.settings.subsystem_view import (
        SubsystemSettingsView,
        build_subsystem_embed,
    )

    embed = await build_subsystem_embed(interaction, subsystem)
    return embed, SubsystemSettingsView(interaction.user, subsystem)


class OpenSettingsPageButton(discord.ui.Button):
    """Opens ``subsystem``'s settings page privately (admins)."""

    def __init__(self, subsystem: str, *, row: int | None = None) -> None:
        super().__init__(
            label=CHANGE_SETTINGS_LABEL,
            style=discord.ButtonStyle.primary,
            row=row,
        )
        self.subsystem = subsystem

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                "Settings can only be changed inside a server.",
                ephemeral=True,
            )
            return
        if not interaction_is_admin(interaction):
            await interaction.response.send_message(
                "❌ Only server admins can change these settings.",
                ephemeral=True,
            )
            return
        if not await settings_manager_enabled(interaction.guild.id):
            await interaction.response.send_message(
                "⚙️ Settings are switched off for this server.",
                ephemeral=True,
            )
            return
        embed, view = await build_settings_page(interaction, self.subsystem)
        from views.private_panel import private_response

        await private_response(interaction, embed, view)


def settings_entry_view(
    author: discord.Member | discord.User,
    subsystem: str,
) -> discord.ui.View:
    """A hub view carrying only the **⚙️ Change settings** button."""
    view = HubView(author)
    view.add_item(OpenSettingsPageButton(subsystem))
    return view


def settings_footer(display: str, extra: str = "") -> str:
    """Summary footer pointing at the button (and the hub path)."""
    base = f"Admins: press {CHANGE_SETTINGS_LABEL} to edit (or !settings → {display})."
    return f"{base} {extra}".strip()


__all__ = [
    "CHANGE_SETTINGS_LABEL",
    "SETTINGS_NATIVE_SUBSYSTEMS",
    "SETTINGS_MANAGER_FLAG",
    "OpenSettingsPageButton",
    "build_settings_page",
    "settings_entry_view",
    "settings_footer",
    "settings_manager_enabled",
]

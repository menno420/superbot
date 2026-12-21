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

import discord

from views.base import HubView, interaction_is_admin

# Subsystems whose configuration lives entirely in their !settings page.
SETTINGS_NATIVE_SUBSYSTEMS: frozenset[str] = frozenset(
    {"automod", "counters", "image_moderation", "security", "welcome"},
)

CHANGE_SETTINGS_LABEL = "⚙️ Change settings"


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
    """Opens ``subsystem``'s settings page as an ephemeral reply (admins)."""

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
        embed, view = await build_settings_page(interaction, self.subsystem)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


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
    "OpenSettingsPageButton",
    "build_settings_page",
    "settings_entry_view",
    "settings_footer",
]

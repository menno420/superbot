"""BooleanSettingToggle — S6 edit widget for ``bool`` SettingSpecs.

Single-click toggle that reads the current value via the
:mod:`services.settings_resolution` resolver and writes the
inverted value via
:class:`services.settings_mutation.SettingsMutationPipeline`.

Allowlisted in
``tests/unit/invariants/test_settings_cog_read_only.py``: this is
one of the eight edit/reset widget files permitted to import the
mutation pipeline.
"""

from __future__ import annotations

import logging

import discord

from views.settings.change_note import change_note
from views.settings.labels import failure_text, plain_value, setting_label
from views.settings.refresh import Panel, refresh_parent

logger = logging.getLogger("bot.views.settings.edit_boolean")


async def toggle_setting(
    interaction: discord.Interaction,
    subsystem: str,
    setting_name: str,
    parent_message: Panel | None = None,
) -> None:
    """Read the current value and write the inverted value.

    Sends an ephemeral confirmation on success and best-effort
    refreshes the parent subsystem-view embed.  Errors from the
    mutation pipeline are reported ephemerally.
    """
    from services.settings_mutation import (
        SettingsMutationError,
        SettingsMutationPipeline,
        save_warning,
    )
    from services.settings_resolution import resolve_setting

    guild = interaction.guild
    if guild is None:
        await interaction.response.send_message(
            "❌ Toggle requires a guild context.",
            ephemeral=True,
        )
        return

    resolution = await resolve_setting(guild.id, subsystem, setting_name)
    if resolution is None:
        await interaction.response.send_message(
            f"❌ Unknown setting **{setting_label(setting_name)}**.",
            ephemeral=True,
        )
        return

    new_value = not bool(resolution.value)
    note = await change_note(guild.id, subsystem, setting_name, new_value)
    try:
        result = await SettingsMutationPipeline().set_value(
            guild,
            subsystem,
            setting_name,
            new_value,
            interaction.user,
        )
    except SettingsMutationError as exc:
        await interaction.response.send_message(
            failure_text(exc),
            ephemeral=True,
        )
        return
    except Exception as exc:  # noqa: BLE001 — defensive
        logger.exception(
            "BooleanSettingToggle: pipeline raised for %s.%s",
            subsystem,
            setting_name,
        )
        await interaction.response.send_message(
            failure_text(exc),
            ephemeral=True,
        )
        return

    if warning := save_warning(result):
        await interaction.response.send_message(warning, ephemeral=True)
    else:
        await interaction.response.send_message(
            f"✅ **{setting_label(setting_name)}** is now "
            f"**{plain_value(result.new_value)}**.{note}",
            ephemeral=True,
        )
    await refresh_parent(interaction, subsystem, parent_message)


__all__ = ["toggle_setting"]

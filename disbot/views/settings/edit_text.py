"""TextSettingModal — S6 edit widget for free-form ``str`` SettingSpecs.

Used for string settings whose ``SettingSpec.allowed_values`` is
empty.  Settings that declare ``allowed_values`` are routed to the
:mod:`views.settings.edit_enum` widget instead.

Allowlisted in ``tests/unit/invariants/test_settings_cog_read_only.py``.
"""

from __future__ import annotations

import logging

import discord

from views.settings.labels import failure_text, plain_value, setting_label
from views.settings.refresh import Panel, refresh_parent

logger = logging.getLogger("bot.views.settings.edit_text")


class TextSettingModal(discord.ui.Modal):
    """Free-form text input for ``str`` settings without ``allowed_values``."""

    def __init__(
        self,
        subsystem: str,
        setting_name: str,
        current_value,
        default_value,
        parent_message: Panel | None = None,
    ) -> None:
        super().__init__(
            title=f"Edit {setting_label(setting_name)}"[:45],
            timeout=180,
        )
        self.subsystem = subsystem
        self.setting_name = setting_name
        self.parent_message = parent_message
        # Multi-line text supports longer values (templates, hint strings).
        self.input: discord.ui.TextInput = discord.ui.TextInput(
            label="New value (text)",
            placeholder=(
                f"Now: {plain_value(current_value)} · default: "
                f"{plain_value(default_value)}"
            )[:100],
            default=str(current_value) if current_value else "",
            required=False,
            max_length=2000,
            style=discord.TextStyle.paragraph,
        )
        self.add_item(self.input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        raw = self.input.value
        from services.settings_mutation import (
            SettingsMutationError,
            SettingsMutationPipeline,
            save_warning,
        )

        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(
                "❌ Edit requires a guild context.",
                ephemeral=True,
            )
            return
        try:
            result = await SettingsMutationPipeline().set_value(
                guild,
                self.subsystem,
                self.setting_name,
                raw,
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
                "TextSettingModal: pipeline raised for %s.%s",
                self.subsystem,
                self.setting_name,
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
                f"✅ Updated `{self.subsystem}.{self.setting_name}` "
                f"= `{result.new_value!r}`.",
                ephemeral=True,
            )
        await refresh_parent(interaction, self.subsystem, self.parent_message)


__all__ = ["TextSettingModal"]

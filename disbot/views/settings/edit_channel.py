"""ChannelSettingSelectView — S7 edit widget for channel-typed settings.

Dispatched when a ``SettingSpec`` declares ``input_hint="channel"``.
The setting's value_type is ``str`` and the underlying value is the
numeric Discord channel ID (or ``""`` to clear).  The widget renders
a native :class:`discord.ui.ChannelSelect` so the operator picks a
channel by name instead of typing an ID.

Mutation path mirrors :func:`views.settings.edit_enum.build_enum_select_view`:

  1. Operator picks a setting in the SubsystemSettingsView's edit
     dropdown.
  2. The dispatcher sees ``SettingSpec.input_hint == "channel"`` and
     replies with an ephemeral message that hosts a
     :class:`ChannelSettingSelectView`.
  3. Operator picks the channel from the native channel select OR
     clicks the "Clear" button to remove the binding.
  4. The callback writes through
     :class:`services.settings_mutation.SettingsMutationPipeline` and
     confirms ephemerally.
"""

from __future__ import annotations

import logging

import discord

from views.settings.labels import plain_value, setting_label

logger = logging.getLogger("bot.views.settings.edit_channel")


async def _write_channel_value(
    interaction: discord.Interaction,
    subsystem: str,
    setting_name: str,
    new_value: str,
    parent_message: discord.Message | None,
) -> None:
    """Shared write path for select + clear callbacks."""
    from services.settings_mutation import (
        SettingsMutationError,
        SettingsMutationPipeline,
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
            subsystem,
            setting_name,
            new_value,
            interaction.user,
        )
    except SettingsMutationError as exc:
        await interaction.response.send_message(
            f"❌ {type(exc).__name__}: {exc}",
            ephemeral=True,
        )
        return
    except Exception as exc:  # noqa: BLE001 — defensive
        logger.exception(
            "ChannelSettingSelect: pipeline raised for %s.%s",
            subsystem,
            setting_name,
        )
        await interaction.response.send_message(
            f"❌ Unexpected error: {type(exc).__name__}: {exc}",
            ephemeral=True,
        )
        return

    if new_value:
        from views.settings.edit_binding import public_channel_warning

        message = (
            f"✅ **{setting_label(setting_name)}** → <#{new_value}> "
            f"(was {plain_value(result.old_value, 'channel')})."
        )
        warning = public_channel_warning(guild, subsystem, setting_name, int(new_value))
        if warning:
            message += "\n" + warning
        await interaction.response.send_message(message, ephemeral=True)
    else:
        await interaction.response.send_message(
            f"✅ **{setting_label(setting_name)}** is no longer set "
            f"(was {plain_value(result.old_value, 'channel')}).",
            ephemeral=True,
        )
    await _refresh_parent(interaction, subsystem, parent_message)


#: Subsystems whose channel settings also accept voice / stage channels.
#: Counters *rename* their channel to show a count — a locked voice channel is
#: the usual choice (the settings hint says so), but the picker only listed
#: text channels, so the 2026-12-20 test's TotalCount voice room showed
#: "No results found".
_VOICE_OK_SUBSYSTEMS: frozenset[str] = frozenset({"counters"})


def channel_types_for(subsystem: str) -> list[discord.ChannelType]:
    """The channel kinds the picker offers for *subsystem*'s settings."""
    if subsystem in _VOICE_OK_SUBSYSTEMS:
        return [
            discord.ChannelType.voice,
            discord.ChannelType.stage_voice,
            discord.ChannelType.text,
        ]
    return [discord.ChannelType.text]


class _ChannelPickSelect(discord.ui.ChannelSelect):
    """Native channel select (text channels; voice too where it fits)."""

    def __init__(
        self,
        subsystem: str,
        setting_name: str,
        parent_message: discord.Message | None,
    ) -> None:
        super().__init__(
            placeholder="Pick a channel…",
            channel_types=channel_types_for(subsystem),
            min_values=1,
            max_values=1,
            row=0,
        )
        self.subsystem = subsystem
        self.setting_name = setting_name
        self.parent_message = parent_message

    async def callback(self, interaction: discord.Interaction) -> None:
        picked = self.values[0]
        await _write_channel_value(
            interaction,
            self.subsystem,
            self.setting_name,
            str(picked.id),
            self.parent_message,
        )


class _ClearChannelButton(discord.ui.Button):
    """Clear the channel binding by writing the empty string."""

    def __init__(
        self,
        subsystem: str,
        setting_name: str,
        parent_message: discord.Message | None,
    ) -> None:
        super().__init__(
            label="Clear",
            style=discord.ButtonStyle.secondary,
            row=1,
        )
        self.subsystem = subsystem
        self.setting_name = setting_name
        self.parent_message = parent_message

    async def callback(self, interaction: discord.Interaction) -> None:
        await _write_channel_value(
            interaction,
            self.subsystem,
            self.setting_name,
            "",
            self.parent_message,
        )


# Extends discord.ui.View directly (not BaseView): specialized lifecycle —
# an ephemeral, pipeline-gated follow-up posted only after the parent panel
# already authorized the actor, so it needs neither BaseView's invoker
# interaction_check nor its on_timeout message-edit (the ephemeral message
# is auto-dismissed by Discord).
class ChannelSettingSelectView(discord.ui.View):
    """Ephemeral follow-up view hosting the channel select + clear button."""

    def __init__(
        self,
        subsystem: str,
        setting_name: str,
        parent_message: discord.Message | None = None,
    ) -> None:
        super().__init__(timeout=180)
        self.add_item(_ChannelPickSelect(subsystem, setting_name, parent_message))
        self.add_item(_ClearChannelButton(subsystem, setting_name, parent_message))


async def _refresh_parent(
    interaction: discord.Interaction,
    subsystem: str,
    parent_message: discord.Message | None,
) -> None:
    if parent_message is None:
        return
    try:
        from views.settings.subsystem_view import build_subsystem_embed

        embed = await build_subsystem_embed(interaction, subsystem)
        await parent_message.edit(embed=embed)
    except Exception as exc:  # noqa: BLE001 — soft-fail
        logger.debug(
            "ChannelSettingSelect: parent-message refresh failed: %s",
            exc,
        )


__all__ = ["ChannelSettingSelectView"]

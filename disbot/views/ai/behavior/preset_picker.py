"""Preset picker — list + apply (PR-C).

Reads ``services.ai_behavior_profile_service.list_presets()`` and
renders a native :class:`discord.ui.Select` so the operator picks
one preset for the previously-chosen scope. Submit calls
``apply_preset`` and renders a confirmation embed.

The view never invokes ``ai_db.*`` directly.
"""

from __future__ import annotations

import logging
from typing import Any

import discord

logger = logging.getLogger("bot.views.ai.behavior.preset_picker")

_TIMEOUT_SECONDS = 180

# Discord's native select caps at 25 options. The catalog has 7
# entries; the cap is enforced anyway so future preset growth fails
# loudly rather than silently dropping rows.
_MAX_OPTIONS = 25


def _admin(user: Any) -> bool:
    # Canonical admin gate — honours the platform owner (config.BOT_OWNER_USER_ID).
    from views.base import member_is_admin

    return member_is_admin(user)


def _reply_rule(mode: str) -> str:
    return {
        "always_reply": "Every message",
        "mention_only": "Only mentions",
        "disabled": "Off",
    }[mode]


def preset_name(key: str) -> str:
    """``helpful_channel`` as people read it: "Helpful channel"."""
    words = key.replace("_", " ").replace("btd6", "Bloons TD 6")
    return words[0].upper() + words[1:]


async def build_preset_picker_embed(*, scope_label: str) -> discord.Embed:
    """Read the catalog and produce the picker embed."""
    from services import ai_behavior_profile_service as svc

    presets = await svc.list_presets()
    embed = discord.Embed(
        title="How should the AI behave here?",
        description=(
            f"Pick one in the menu for **{scope_label}**. This changes when I answer immediately. "
            "The level and waiting time set here stay as they are."
        ),
        color=discord.Color.blurple(),
    )
    for preset in presets[:_MAX_OPTIONS]:
        embed.add_field(
            name=preset_name(preset.key),
            value=f"{preset.headline} · {_reply_rule(preset.recommended_mode)}",
            inline=False,
        )
    return embed


class _PresetSelect(discord.ui.Select):
    def __init__(
        self,
        *,
        scope: str,
        target_id: int,
        target_label: str,
        options: list[discord.SelectOption],
        preset_lookup: dict[str, int],
    ) -> None:
        super().__init__(
            placeholder="Pick a preset…",
            min_values=1,
            max_values=1,
            options=options,
        )
        self._scope = scope
        self._target_id = target_id
        self._target_label = target_label
        self._preset_lookup = preset_lookup

    async def callback(self, interaction: discord.Interaction) -> None:
        from services import ai_behavior_profile_service as svc

        chosen_key = self.values[0]
        preset_id = self._preset_lookup.get(chosen_key)
        if preset_id is None:
            await interaction.response.send_message(
                "❌ That preset no longer exists. Open the page again.",
                ephemeral=True,
            )
            return
        if interaction.guild is None:
            await interaction.response.send_message(
                "❌ Open this inside a server.",
                ephemeral=True,
            )
            return
        try:
            result = await svc.apply_preset(
                guild_id=interaction.guild.id,
                scope=self._scope,
                target_id=self._target_id,
                preset_id=preset_id,
                actor=interaction.user,
            )
        except svc.BehaviorPresetError:
            await interaction.response.send_message(
                "❌ Not saved: this preset can't be used here. Open the page again.",
                ephemeral=True,
            )
            return
        except Exception:  # noqa: BLE001 — defensive
            logger.exception(
                "PresetPicker: apply failed scope=%s target=%s preset=%s",
                self._scope,
                self._target_id,
                chosen_key,
            )
            await interaction.response.send_message(
                "❌ Not saved: something went wrong on my side. Try again in a minute.",
                ephemeral=True,
            )
            return

        await interaction.response.send_message(
            f"✅ {self._target_label} now uses **{preset_name(result.preset_key)}**.",
            ephemeral=True,
        )


class PresetPickerView(discord.ui.View):
    """Wrap a :class:`_PresetSelect` for one scope + target.

    Open it with :meth:`create`. The menu has to be there when the message is
    sent: Discord only calls the view once somebody presses something in it.
    """

    @classmethod
    async def create(
        cls, *, scope: str, target_id: int, target_label: str
    ) -> PresetPickerView:
        view = cls(scope=scope, target_id=target_id, target_label=target_label)
        await view._load_options()
        return view

    def __init__(self, *, scope: str, target_id: int, target_label: str) -> None:
        super().__init__(timeout=_TIMEOUT_SECONDS)
        self._scope = scope
        self._target_id = target_id
        self._target_label = target_label

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not _admin(interaction.user):
            await interaction.response.send_message(
                "❌ Administrator permission required.",
                ephemeral=True,
            )
            return False
        return True

    async def _load_options(self) -> None:
        from services import ai_behavior_profile_service as svc

        presets = await svc.list_presets()
        options: list[discord.SelectOption] = []
        lookup: dict[str, int] = {}
        for preset in presets[:_MAX_OPTIONS]:
            options.append(
                discord.SelectOption(
                    label=preset_name(preset.key)[:100],
                    description=f"{_reply_rule(preset.recommended_mode)} · {preset.headline}"[
                        :100
                    ],
                    value=preset.key,
                ),
            )
            lookup[preset.key] = preset.preset_id
        if not options:
            return
        select = _PresetSelect(
            scope=self._scope,
            target_id=self._target_id,
            target_label=self._target_label,
            options=options,
            preset_lookup=lookup,
        )
        self.add_item(select)


__all__ = ["PresetPickerView", "build_preset_picker_embed"]

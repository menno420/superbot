"""InvalidSettingsView — settings whose current value fails coercion (S5).

Walks every declared ``SettingSpec`` for the calling guild and reports
the ones that
:func:`services.settings_resolution.resolve_setting` flags as
``valid=False``.  In v1 that covers two cases:

* The KV row contains a value that cannot be coerced to the declared
  ``value_type`` (e.g. ``"abc"`` for an ``int`` spec).
* The KV row's coerced value is rejected by the spec's
  ``validator`` (raised ``ValueError`` or ``TypeError``).

Both cases fall back to the declared default at the resolver layer,
so production behaviour is safe.  This view surfaces the gap so an
operator can fix it.
"""

from __future__ import annotations

import discord

from views.base import HubView
from views.settings.labels import plain_value, setting_label


async def build_invalid_embed(
    interaction: discord.Interaction,
) -> discord.Embed:
    embed = discord.Embed(
        title="⚠️ Invalid settings",
        description=(
            "Settings whose saved value SuperBot can't use (wrong type or "
            "out of range). Until you fix them, SuperBot uses the default. "
            "Open the feature in `!settings` and change or reset the value."
        ),
        color=discord.Color.orange(),
    )

    guild_id = interaction.guild_id
    if guild_id is None:
        embed.add_field(
            name="Result",
            value="*Run this inside a server.*",
            inline=False,
        )
        return embed

    from core.runtime.subsystem_schema import all_schemas
    from services.settings_resolution import resolve_setting

    invalid: list[str] = []
    scanned = 0
    for sub_name, schema in sorted(all_schemas().items()):
        for spec in schema.settings:
            scanned += 1
            try:
                resolution = await resolve_setting(guild_id, sub_name, spec.name)
            except Exception:  # noqa: BLE001 — soft-fail per row
                invalid.append(
                    f"**{sub_name}** · {setting_label(spec.name)} — "
                    "could not be read right now",
                )
                continue
            if resolution is None or resolution.valid:
                continue
            diag = f" ({resolution.diagnostics[0]})" if resolution.diagnostics else ""
            invalid.append(
                f"**{sub_name}** · {setting_label(spec.name)} = "
                f"{plain_value(resolution.raw)} → using "
                f"{plain_value(resolution.default)}{diag}",
            )

    if not invalid:
        embed.add_field(
            name="Result",
            value=f"*✅ Every saved setting is usable. ({scanned} checked.)*",
            inline=False,
        )
        return embed

    embed.add_field(
        name=f"Invalid settings ({len(invalid)} of {scanned} scanned)",
        value="\n".join(invalid)[:1024],
        inline=False,
    )
    return embed


class _BackToHubButton(discord.ui.Button):
    def __init__(self) -> None:
        super().__init__(
            label="Back to Hub",
            style=discord.ButtonStyle.secondary,
            emoji="↩",
            custom_id="settings_invalid.back",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        from views.settings.hub import SettingsHubView

        view = await SettingsHubView.create(
            interaction.user,
            interaction.guild_id,
        )
        await interaction.response.edit_message(
            embed=SettingsHubView.build_embed(),
            view=view,
        )


class InvalidSettingsView(HubView):
    """Read-only diagnostic panel listing invalid resolutions."""

    def __init__(self, author) -> None:
        super().__init__(author)
        self.add_item(_BackToHubButton())


__all__ = ["InvalidSettingsView", "build_invalid_embed"]

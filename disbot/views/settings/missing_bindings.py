"""MissingBindingsView — channel/role slots that are not set (S5).

Owner-facing wording since the 2026-12-21 re-test (no "status=unresolved",
"kind-drift" or "(planned)"); also flags log channels @everyone can read.


Read-only diagnostic that surfaces every declared :class:`BindingSpec`
for the calling guild whose runtime status is anything other than
``bound`` — typically ``unresolved`` (no binding row yet),
``missing`` (the target disappeared from Discord), or ``invalid``
(kind drift).
"""

from __future__ import annotations

import discord

from views.base import HubView

_STATUS_WORDS = {
    "unresolved": "not set",
    "missing": "the channel or role was deleted",
    "invalid": "set to the wrong kind of channel or role",
}


def _feature_name(subsystem: str) -> str:
    from utils.subsystem_registry import SUBSYSTEMS

    meta = SUBSYSTEMS.get(subsystem) or {}
    return str(meta.get("display_name") or subsystem.replace("_", " ").title())


async def build_missing_bindings_embed(
    interaction: discord.Interaction,
) -> discord.Embed:
    embed = discord.Embed(
        title="🔗 Channels & roles not set",
        description=(
            "Channel and role slots SuperBot can use that are not set, or "
            "point at something deleted. **Required** ones stop a feature; "
            "optional ones only add extras. Set any of them from the "
            "feature's page: `!settings` → pick the feature → "
            "**Change a channel or role**."
        ),
        color=discord.Color.gold(),
    )

    guild_id = interaction.guild_id
    if guild_id is None:
        embed.add_field(
            name="Result",
            value="*Run this inside a server.*",
            inline=False,
        )
        return embed

    from core.runtime import resources
    from core.runtime.bindings import get_binding
    from core.runtime.subsystem_schema import BindingKind, all_schemas
    from utils.channel_privacy import is_log_destination, is_visible_to_everyone
    from views.settings.labels import setting_label

    required_rows: list[str] = []
    optional_rows: list[str] = []
    public_logs: list[str] = []
    scanned = 0
    guild = interaction.guild
    for sub_name, schema in sorted(all_schemas().items()):
        for spec in schema.bindings:
            scanned += 1
            where = f"**{_feature_name(sub_name)}** · {setting_label(spec.name)}"
            try:
                value = await get_binding(guild_id, sub_name, spec.name)
            except Exception:  # noqa: BLE001 — soft-fail per row
                optional_rows.append(f"{where} — could not be read right now")
                continue
            if value.is_bound:
                if (
                    guild is not None
                    and spec.kind is BindingKind.CHANNEL
                    and value.target_id is not None
                    and is_log_destination(sub_name, spec.name)
                ):
                    channel = resources.resolve_channel(
                        guild, channel_id=int(value.target_id)
                    )
                    if channel is not None and is_visible_to_everyone(channel):
                        public_logs.append(f"{where} — {channel.mention}")
                continue
            status = _STATUS_WORDS.get(value.status.value, value.status.value)
            row = f"{where} — {status}"
            (required_rows if spec.required else optional_rows).append(row)

    if public_logs:
        from utils.channel_privacy import MAKE_STAFF_ONLY_STEPS

        embed.add_field(
            name=f"⚠️ Log channels everyone can read ({len(public_logs)})",
            value=(
                "\n".join(public_logs)
                + f"\nMake them staff-only ({MAKE_STAFF_ONLY_STEPS}), or pick "
                "a staff-only channel."
            )[:1024],
            inline=False,
        )
    if required_rows:
        embed.add_field(
            name=f"Required ({len(required_rows)})",
            value="\n".join(required_rows)[:1024],
            inline=False,
        )
    if optional_rows:
        embed.add_field(
            name=f"Optional ({len(optional_rows)})",
            value="\n".join(optional_rows)[:1024],
            inline=False,
        )
    if not (required_rows or optional_rows or public_logs):
        embed.add_field(
            name="Result",
            value=f"*✅ Everything is set. ({scanned} slots checked.)*",
            inline=False,
        )
    embed.set_footer(text=f"{scanned} channel/role slots checked.")
    return embed


class _BackToHubButton(discord.ui.Button):
    def __init__(self) -> None:
        super().__init__(
            label="Back to Hub",
            style=discord.ButtonStyle.secondary,
            emoji="↩",
            custom_id="settings_missing_bindings.back",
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


class MissingBindingsView(HubView):
    """Read-only diagnostic panel listing unbound + invalid bindings."""

    def __init__(self, author) -> None:
        super().__init__(author)
        self.add_item(_BackToHubButton())


__all__ = ["MissingBindingsView", "build_missing_bindings_embed"]

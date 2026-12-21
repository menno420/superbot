"""NeedsSetupView — subsystems whose declared shape is missing setup (S5).

Read-only diagnostic that lists subsystems whose
:class:`SubsystemSchema` declares required bindings or required
resource requirements.  In v1 the "needs setup" signal is the set
of declared *required* binding slots — the actual binding-row
status (bound vs unresolved) lives on the
:class:`MissingBindingsView`.  This panel is the planning view: it
shows what each subsystem *expects* to be configured before it
can fully function.
"""

from __future__ import annotations

import discord

from views.settings.labels import setting_label

from utils.subsystem_registry import SUBSYSTEMS
from views.base import HubView


def _gather_required_bindings() -> dict[str, list[str]]:
    """Return ``{subsystem: [required binding names]}``."""
    from core.runtime.subsystem_schema import all_schemas

    out: dict[str, list[str]] = {}
    for name, schema in sorted(all_schemas().items()):
        required = [b.name for b in schema.bindings if b.required]
        if required:
            out[name] = required
    return out


def _gather_required_resources() -> dict[str, list[str]]:
    """Return ``{subsystem: [required resource intents]}``."""
    from core.runtime.resource_specs import ProvisioningPriority
    from core.runtime.subsystem_schema import all_schemas

    out: dict[str, list[str]] = {}
    for name, schema in sorted(all_schemas().items()):
        required = [
            r.intent
            for r in schema.resource_requirements
            if r.provisioning.priority == ProvisioningPriority.REQUIRED
        ]
        if required:
            out[name] = required
    return out


def _feature(subsystem: str) -> str:
    meta = SUBSYSTEMS.get(subsystem) or {}
    return str(meta.get("display_name") or subsystem.replace("_", " ").title())


async def build_needs_setup_embed(
    interaction: discord.Interaction,
) -> discord.Embed:
    del interaction  # guild-independent view — uses declarations only
    embed = discord.Embed(
        title="📋 Needs setup",
        description=(
            "Features that need a channel, role or other resource before "
            "they work. To see which of them are actually missing in this "
            "server, open **Missing channels/roles**."
        ),
        color=discord.Color.gold(),
    )
    bindings = _gather_required_bindings()
    resources = _gather_required_resources()

    if not bindings and not resources:
        embed.add_field(
            name="Result",
            value="*No feature needs anything set up before it works.*",
            inline=False,
        )
        return embed

    if bindings:
        lines = [
            f"**{_feature(sub)}** — needs: {', '.join(setting_label(b) for b in names)}"
            for sub, names in sorted(bindings.items())
        ]
        embed.add_field(
            name=f"Required channels/roles ({sum(len(v) for v in bindings.values())})",
            value="\n".join(lines)[:1024],
            inline=False,
        )

    if resources:
        lines = [
            f"**{_feature(sub)}** — needs: {', '.join(setting_label(r) for r in names)}"
            for sub, names in sorted(resources.items())
        ]
        embed.add_field(
            name=f"Required resources ({sum(len(v) for v in resources.values())})",
            value="\n".join(lines)[:1024],
            inline=False,
        )

    # Display-only count to give an at-a-glance read of subsystem coverage.
    declared_subs = {s for s in SUBSYSTEMS}
    embed.set_footer(
        text=(
            f"{len(bindings)} feature(s) need a channel or role · "
            f"{len(resources)} need another resource · "
            f"{len(declared_subs)} features in total."
        ),
    )
    return embed


class _BackToHubButton(discord.ui.Button):
    def __init__(self) -> None:
        super().__init__(
            label="Back to Hub",
            style=discord.ButtonStyle.secondary,
            emoji="↩",
            custom_id="settings_needs_setup.back",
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


class NeedsSetupView(HubView):
    """Read-only diagnostic panel listing required bindings + resources."""

    def __init__(self, author) -> None:
        super().__init__(author)
        self.add_item(_BackToHubButton())


__all__ = ["NeedsSetupView", "build_needs_setup_embed"]

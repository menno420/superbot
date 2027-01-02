"""Preset selector section — drafts a bundle of operations at once.

Consumes :mod:`services.automation_templates`'s ``SERVER_PRESETS``
(minimal / community / gaming / moderation-heavy / economy / custom)
and adapts each preset's ``PresetOperation`` items into
``SetupOperation`` drafts via
:func:`services.setup_operations.preset_operations_to_setup_operations`.

Flow:

1. Operator clicks "Load preset".
2. The embed combines presets with the same available destinations.
3. A select lists each preset's slug + display name.
4. On pick, the section shows a preview embed listing the staged ops
   from the preset (read-only — nothing in the draft yet).
5. Templates missing channel IDs use the registered manual picker.
   Only concrete bundles can be staged together.
6. Final Review applies the staged ops in the canonical order
   (PR 11).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord

from services import setup_access, setup_draft, setup_session
from services.automation_templates import (
    SERVER_PRESETS,
    ServerPreset,
    get_preset,
    preview_preset,
)
from services.setup_operations import preset_operations_to_setup_operations
from services.setup_sections import REGISTRY, SetupSection
from views.base import BaseView
from views.setup.picker import show_picker, step_for

if TYPE_CHECKING:
    from views.setup.hub import SetupHubView

logger = logging.getLogger("bot.views.setup.sections.preset_select")

SLUG = "preset_select"


def _destinations(preset: ServerPreset) -> dict[tuple[str, str], str]:
    from views.setup.sections.channels import _all_channel_bindings, _destination

    supported = {(sub, spec.name) for sub, spec in _all_channel_bindings()}
    slots = [
        (str(op.payload.get("subsystem")), str(op.payload.get("binding_name")))
        for op in preset.operations
        if op.kind == "bind_channel"
    ]
    return {slot: _destination(*slot) for slot in slots if slot in supported}


def _summary(preset: ServerPreset) -> str:
    if _needs_channels(preset.slug):
        return ", ".join(_destinations(preset).values()) or "No available destinations."
    return preset.description


def _available_presets() -> list[ServerPreset]:
    """Offer each distinct channel picker once, keeping the original slug."""
    seen: set[frozenset[tuple[str, str]]] = set()
    available = []
    for preset in SERVER_PRESETS:
        if not preset.operations:
            continue
        if _needs_channels(preset.slug):
            slots = frozenset(_destinations(preset))
            if not slots or slots in seen:
                continue
            seen.add(slots)
        available.append(preset)
    return available


def _preset_options() -> list[discord.SelectOption]:
    options: list[discord.SelectOption] = []
    for preset in _available_presets():
        options.append(
            discord.SelectOption(
                label=preset.display_name[:100],
                value=preset.slug,
                description=_summary(preset)[:100] or None,
            ),
        )
    return options or [
        discord.SelectOption(label="(no presets)", value="_none"),
    ]


# ---------------------------------------------------------------------------
# Embed
# ---------------------------------------------------------------------------


def build_preset_embed() -> discord.Embed:
    embed = discord.Embed(
        title="🎛 Load a preset",
        description=(
            "Preview a group of channels or skip this step to choose them later. "
            "Presets with the same channels appear once. "
            "Nothing changes until you press Apply in Check changes."
        ),
        color=discord.Color.blurple(),
    )
    for preset in _available_presets():
        embed.add_field(
            name=preset.display_name,
            value=_summary(preset),
            inline=False,
        )
    embed.set_footer(
        text="Picking a preset opens a preview before you choose channels."
    )
    return embed


def _needs_channels(slug: str) -> bool:
    preset = get_preset(slug)
    return bool(
        preset
        and any(
            op.kind == "bind_channel" and not op.payload.get("target_id")
            for op in preset.operations
        )
    )


def build_preview_embed(preset_slug: str) -> discord.Embed:
    preset = get_preset(preset_slug)
    if preset is None:
        return discord.Embed(
            title="🎛 Preset preview",
            description=f"Unknown preset `{preset_slug}`.",
            color=discord.Color.red(),
        )
    if _needs_channels(preset_slug):
        names = list(_destinations(preset).values())
        return discord.Embed(
            title=f"{preset.display_name} · preview",
            description=(
                f"Available destinations: **{len(names)}**. "
                "Choosing a channel replaces the previous choice for that destination. "
                "Review the change before you press Apply."
            ),
            color=discord.Color.blurple(),
        ).add_field(
            name="Channels",
            value="\n".join(f"• {name}" for name in names)
            or "No destinations available. Use the individual steps instead.",
        )
    preview = preview_preset(preset)
    embed = discord.Embed(
        title=f"🎛 {preset.display_name} · preview",
        description=(
            f"**{preview.operation_count}** suggestions. "
            + (
                "Choose channels individually. Only supported destinations can be staged."
                if _needs_channels(preset_slug)
                else "Review before adding to the draft."
                if preview.operations
                else "Custom starts empty. Choose individual sections in the wizard."
            )
        ),
        color=discord.Color.blurple(),
    )
    op_lines = [
        f"• {op.description or '(no description)'}" for op in preview.operations[:10]
    ]
    if len(preview.operations) > 10:
        op_lines.append(f"_+{len(preview.operations) - 10} more_")
    embed.add_field(
        name="Operations",
        value="\n".join(op_lines) or "_empty_",
        inline=False,
    )
    if preview.warnings:
        embed.add_field(
            name="Warnings",
            value="\n".join(f"• {w}" for w in preview.warnings),
            inline=False,
        )
    embed.set_footer(text="Nothing applies until you confirm in Check changes.")
    return embed


# ---------------------------------------------------------------------------
# Confirm view
# ---------------------------------------------------------------------------


class _ConfirmPresetView(BaseView):
    """Confirm-or-cancel staging.  Drafts on confirm."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        *,
        preset_slug: str,
        timeout: int = 180,
    ) -> None:
        super().__init__(author, public=False, timeout=timeout)
        self.preset_slug = preset_slug
        if _needs_channels(preset_slug):
            self._confirm.label = "Choose channels"

    @discord.ui.button(
        label="Add to draft",
        style=discord.ButtonStyle.success,
        emoji="📥",
    )
    async def _confirm(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        del button
        guild = interaction.guild
        member = interaction.user
        session = await setup_session.resume_session(guild.id) if guild else None
        if step_for(self) is not None and (
            not session or session.setup_status != "in_progress"
        ):
            await interaction.response.send_message(
                "This setup has ended. Reopen /setup to choose a preset.",
                ephemeral=True,
            )
            return
        if not (
            guild
            and isinstance(member, discord.Member)
            and member.guild.id == guild.id
            and setup_access.can_apply_setup(member, session)
        ):
            await interaction.response.send_message(
                "Only the owner or a delegated setup admin can change this draft.",
                ephemeral=True,
            )
            return
        if self.is_finished():
            await interaction.response.send_message(
                "Already reviewed. Reopen Load preset to start again.", ephemeral=True
            )
            return
        preset = get_preset(self.preset_slug)
        if preset and _needs_channels(self.preset_slug):
            from views.setup.sections.channels import preset_channel_picker

            slots = set(_destinations(preset))
            picker, count = preset_channel_picker(member, slots)
            destinations = "1 destination" if count == 1 else f"{count} destinations"
            guidance = (
                "Pick a destination, then a channel. Use a private staff channel for logs. "
                "Your choice replaces the previous channel only when you press Apply."
                if count
                else "Use individual setup sections to configure these features."
            )
            if step_for(self) is not None:
                await show_picker(
                    interaction,
                    parent=self,
                    view=picker or PresetSectionView(member),
                    embed=discord.Embed(
                        title=f"{preset.display_name} · {destinations}",
                        description=f"Nothing prepared yet. {guidance}",
                    ),
                )
                return
            self.stop()
            await interaction.response.edit_message(
                content=f"**{preset.display_name}** · {destinations}. "
                f"Nothing prepared yet. {guidance}",
                embed=None,
                view=picker,
            )
            return
        self.stop()
        await interaction.response.edit_message(
            content="Adding to the draft…", view=None
        )
        await _stage_preset(interaction, self.preset_slug, acknowledged=True)

    @discord.ui.button(
        label="Cancel",
        style=discord.ButtonStyle.secondary,
    )
    async def _cancel(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        del button
        if step_for(self) is not None:
            await show_picker(
                interaction,
                parent=self,
                view=PresetSectionView(interaction.user),
                embed=build_preset_embed(),
            )
            return
        for child in self.children:
            child.disabled = True  # type: ignore[attr-defined]
        await interaction.response.edit_message(
            content="Cancelled. Your draft is unchanged.",
            view=self,
        )
        self.stop()


class _PresetPickSelect(discord.ui.Select):
    """Preset picker — opens the preview + confirm view."""

    def __init__(self) -> None:
        super().__init__(
            placeholder="Pick a preset…",
            min_values=1,
            max_values=1,
            options=_preset_options(),
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        slug = self.values[0]
        if slug == "_none":
            await interaction.response.send_message(
                "No presets are available. Choose channels in the individual steps.",
                ephemeral=True,
            )
            return
        embed = build_preview_embed(slug)
        preset = get_preset(slug)
        if not preset or not preset.operations:
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return
        view = _ConfirmPresetView(interaction.user, preset_slug=slug)
        await show_picker(interaction, parent=self.view, view=view, embed=embed)


class PresetSectionView(BaseView):
    """Entry view — hosts the preset-picker select."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        *,
        timeout: int = 300,
    ) -> None:
        super().__init__(author, public=False, timeout=timeout)
        self.add_item(_PresetPickSelect())


# ---------------------------------------------------------------------------
# Stage every op from a preset
# ---------------------------------------------------------------------------


async def _stage_preset(
    interaction: discord.Interaction,
    preset_slug: str,
    *,
    acknowledged: bool = False,
) -> None:
    guild = interaction.guild
    if guild is None:
        await interaction.response.send_message(
            "This can only be used in a server.",
            ephemeral=True,
        )
        return

    preset = get_preset(preset_slug)
    if preset is None:
        await interaction.response.send_message(
            f"Unknown preset `{preset_slug}`.",
            ephemeral=True,
        )
        return

    ops = preset_operations_to_setup_operations(
        list(preset.operations),
        preset_slug=preset_slug,
    )

    staged = 0
    failed: list[str] = []
    for op in ops:
        # Build a per-op label.  The preset's PresetOperation.description
        # is already a sentence; we prefix the kind for the embed line.
        label = f"[{preset.display_name}] {op.kind}"
        if op.subsystem:
            label += f" · {op.subsystem}"
        if op.binding_name:
            label += f".{op.binding_name}"
        if op.setting_name:
            label += f".{op.setting_name}"
        if op.value is not None:
            label += f" = {op.value}"
        try:
            await setup_draft.append(
                op,
                guild_id=guild.id,
                actor_id=interaction.user.id,
                label=label,
                staging_kind="preset",
                section_slug=SLUG,
            )
            staged += 1
        except Exception:
            logger.exception(
                "preset %s: append failed for op kind=%s",
                preset_slug,
                op.kind,
            )
            failed.append(label)

    try:
        await setup_session.mark_in_progress(guild.id, step=SLUG)
    except Exception:
        logger.exception("preset_select: mark_in_progress failed")

    try:
        pending = await setup_draft.count(guild.id)
    except Exception:
        logger.exception("preset_select: setup_draft.count failed")
        pending = 0

    summary_lines = [
        f"✅ Prepared **{staged}** choices from preset `{preset_slug}`.",
        f"Choices in the draft: **{pending}**.",
    ]
    if failed:
        summary_lines.append(
            f"⚠️ Failed to prepare **{len(failed)}** choices. Please try again."
        )
    if acknowledged:
        await interaction.edit_original_response(
            content="\n".join(summary_lines), view=None
        )
        return
    await interaction.response.send_message(
        "\n".join(summary_lines),
        ephemeral=True,
    )


# ---------------------------------------------------------------------------
# Section entry point
# ---------------------------------------------------------------------------


async def run(interaction: discord.Interaction, hub: SetupHubView) -> None:
    del hub
    guild = interaction.guild
    if guild is None:
        await interaction.response.send_message(
            "This can only be used in a server.",
            ephemeral=True,
        )
        return

    embed = build_preset_embed()
    view = PresetSectionView(interaction.user)
    await interaction.response.send_message(
        embed=embed,
        view=view,
        ephemeral=True,
    )


async def _build_detail_embed(guild: discord.Guild, **kwargs: object) -> discord.Embed:
    return build_preset_embed()


def _build_detail_view(
    author: discord.Member | discord.User, **kwargs: object
) -> PresetSectionView:
    return PresetSectionView(author)


REGISTRY.register(
    SetupSection(
        slug=SLUG,
        about="Choose a group of channels to set up together.",
        label="Load preset",
        style=discord.ButtonStyle.success,
        run=run,
        customize=run,
        detail_embed_builder=_build_detail_embed,
        detail_view_builder=_build_detail_view,
        emoji="🎛",
        order=25,
        depths=frozenset({"advanced"}),
        description_if_skipped=(
            "No preset is added. Configure channels, cleanup, and "
            "routing one section at a time, or load a preset later."
        ),
    ),
)


__all__ = [
    "PresetSectionView",
    "SLUG",
    "build_preset_embed",
    "build_preview_embed",
    "run",
]

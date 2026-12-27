"""SubsystemSettingsView — per-subsystem drill-down.

Renders the long-term subsystem-page shape:

* Header: subsystem display name + visibility tier + emoji.
* Scalar settings — pulled from :mod:`services.settings_resolution`
  per-guild so the panel shows the *current* effective value, its
  provenance, validity, and declared default.
* Bindings — declared :class:`BindingSpec`s with kind + required +
  hint.  Today the view shows the declared shape only; the binding
  edit control is still on the roadmap (planned alongside the setup
  wizard's binding section, which shares the picker widgets).
* Resource requirements — declared :class:`ResourceRequirement`s with
  priority + suggested name.
* Related cog panel — if the subsystem declares panel-shaped
  ``entry_points`` (anything ending in ``menu``), they are listed
  for quick reference.
* Edit Setting select (S6) — routes by ``input_hint`` / ``value_type``
  / ``allowed_values`` to the right widget: boolean toggle, free-form
  text/number modal, enum select, native channel/role select, or
  numeric-presets buttons.  Every widget writes through
  :class:`services.settings_mutation.SettingsMutationPipeline`.
* Reset Setting select (S6) — restores the spec's default value via
  the same pipeline.
* "↩ Back to Hub" button.
"""

from __future__ import annotations

import logging
import textwrap
from typing import Any

import discord

from core.runtime.interaction_helpers import SourcePanel
from utils.subsystem_registry import SUBSYSTEMS
from views.base import HubView
from views.navigation import attach_back_button
from views.paginated_select import attach_windowed_select
from views.settings.labels import plain_value, setting_label

logger = logging.getLogger("bot.views.settings.subsystem_view")


_FIELD_VALUE_CAP = 1000
_MAX_PANEL_BUTTONS = 4


def _truncate(text: str, *, limit: int = _FIELD_VALUE_CAP) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def _format_value(spec: Any, value: Any) -> str:
    """Owner-facing rendering of a setting value."""
    hint = (getattr(spec, "input_hint", "") or "").strip().lower()
    if spec.value_type is bool:
        return "On" if bool(value) else "Off"
    if hint in ("channel", "role"):
        if value in (None, "", 0, "0"):
            return "not set"
        return f"<#{value}>" if hint == "channel" else f"<@&{value}>"
    if value is None or value == "":
        return "not set"
    return f"`{value}`"


def _unset_text(spec: Any) -> str:
    """``spec.unset_label()`` when declared, else ``""``; never raises."""
    fn = getattr(spec, "unset_label", None)
    if fn is None:
        return ""
    try:
        return str(fn())
    except Exception:  # noqa: BLE001 — a label must never break the page
        logger.debug("settings page: unset_label for %s failed", spec.name)
        return ""


async def _resolve_settings_block(
    guild_id: int | None,
    subsystem: str,
    guild: discord.Guild | None = None,
) -> list[str]:
    """Return one owner-facing line per declared SettingSpec.

    Uses :func:`services.settings_resolution.resolve_setting` so the line
    shows the *current* value for this server, marked *(default)* while it
    is still the declared default and ⚠️ when the stored value is invalid.
    When ``guild_id`` is None (DM invocation) the declared default is shown.
    """
    from core.runtime.subsystem_schema import get_schema
    from views.settings.edit_binding import humanize

    schema = get_schema(subsystem)
    if schema is None or not schema.settings:
        return []
    listed = [spec for spec in schema.settings if not spec.own_screen]
    lines: list[str] = []
    if guild_id is None:
        for spec in listed:
            lines.append(
                f"**{humanize(spec.name)}** — {_format_value(spec, spec.default)} "
                "*(default)*",
            )
        return lines
    from services.settings_resolution import resolve_setting

    for spec in listed:
        label = humanize(spec.name)
        try:
            resolution = await resolve_setting(guild_id, subsystem, spec.name)
        except Exception as exc:  # noqa: BLE001 — fail-soft per panel field
            logger.debug(
                "settings page: resolve %s.%s failed: %s", subsystem, spec.name, exc
            )
            lines.append(f"**{label}** — ⚠️ could not be read right now")
            continue
        if resolution is None or resolution.provenance == "default":
            inherited = _unset_text(spec)
            if inherited:
                lines.append(f"**{label}** — {inherited}")
                continue
        if resolution is None:
            lines.append(
                f"**{label}** — {_format_value(spec, spec.default)} *(default)*"
            )
            continue
        line = f"**{label}** — {_format_value(spec, resolution.value)}"
        if resolution.provenance == "default":
            line += " *(default)*"
        if not resolution.valid:
            line += " ⚠️ invalid — pick a new value"
        elif (
            guild is not None
            and spec.input_hint == "channel"
            and str(resolution.value or "").isdigit()
            and _is_public_log(guild, subsystem, spec.name, int(resolution.value))
        ):
            line += PUBLIC_MARK
        lines.append(line)
    return lines


PUBLIC_MARK = " ⚠️ **everyone can read this**"


def _is_public_log(
    guild: discord.Guild,
    subsystem: str,
    name: str,
    target_id: int,
) -> bool:
    """A staff-only channel slot that @everyone can read (re-test 2026-12-21)."""
    from core.runtime import resources
    from utils.channel_privacy import is_log_destination, is_visible_to_everyone

    if not is_log_destination(subsystem, name):
        return False
    channel = resources.resolve_channel(guild, channel_id=target_id)
    return channel is not None and is_visible_to_everyone(channel)


async def _bindings_block(
    guild_id: int | None,
    subsystem: str,
    guild: discord.Guild | None = None,
) -> list[str]:
    """One line per declared binding with its *current* target.

    Read from :func:`core.runtime.bindings.get_binding` (the canonical
    binding read — no cache), so the page shows what is set right now, not
    just the declared slot shape.
    """
    from core.runtime.subsystem_schema import BindingKind, get_schema
    from views.settings.edit_binding import humanize, mention_for

    schema = get_schema(subsystem)
    if schema is None or not schema.bindings:
        return []
    out: list[str] = []
    for spec in schema.bindings:
        label = humanize(spec.name)
        suffix = "" if spec.required else " *(optional)*"
        target: str = "not set"
        if guild_id is not None:
            try:
                from core.runtime.bindings import get_binding

                value = await get_binding(guild_id, subsystem, spec.name)
                if value.target_id is not None:
                    target = mention_for(spec.kind, int(value.target_id))
                    if (
                        guild is not None
                        and spec.kind is BindingKind.CHANNEL
                        and _is_public_log(
                            guild, subsystem, spec.name, int(value.target_id)
                        )
                    ):
                        target += PUBLIC_MARK
            except Exception as exc:  # noqa: BLE001 — fail-soft per line
                logger.debug(
                    "settings page: binding %s.%s read failed: %s",
                    subsystem,
                    spec.name,
                    exc,
                )
                target = "⚠️ could not be read right now"
        out.append(f"**{label}** — {target}{suffix}")
    return out


def _domain_panels_block(subsystem: str) -> list[str]:
    """The subsystem's declared domain-config destinations (Settings Phase 2).

    A ``DomainPanelSpec`` is *why* a group like cleanup or help is actionable
    at all; each one also gets its own button on this page (see
    :class:`_OpenDomainPanelButton`).
    """
    from core.runtime.subsystem_schema import get_schema

    schema = get_schema(subsystem)
    if schema is None or not schema.domain_panels:
        return []
    return [
        (
            f"**{panel.name}** — {panel.description}"
            if panel.description
            else f"**{panel.name}**"
        )
        for panel in schema.domain_panels
    ]


def _related_commands_block(subsystem: str) -> list[str]:
    """List the subsystem's entry_points so the operator can jump to
    the existing cog panel (e.g. ``!xpmenu``).  Read-only — this is
    just a documentation aid.
    """
    meta = SUBSYSTEMS.get(subsystem)
    if not meta:
        return []
    entry_points = meta.get("entry_points") or ()
    if not entry_points:
        return []
    return [f"`!{ep}`" for ep in entry_points]


async def build_subsystem_embed(
    interaction: discord.Interaction,
    subsystem: str,
) -> discord.Embed:
    """Build the per-subsystem page embed for ``!settings``.

    Args:
        interaction: The interaction whose ``guild_id`` drives
            per-guild value resolution.  ``None`` (DM) renders the
            schema declaration only.
        subsystem: The SUBSYSTEMS key.
    """
    meta = SUBSYSTEMS.get(subsystem) or {}
    title_emoji = meta.get("emoji", "⚙️")
    display = meta.get("display_name", subsystem)
    desc = meta.get("description", "")

    guild_id = interaction.guild_id

    embed = discord.Embed(
        title=f"{title_emoji} {display}",
        description=f"_{desc}_" if desc else None,
        color=discord.Color.blurple(),
    )

    setting_lines = await _resolve_settings_block(
        guild_id, subsystem, getattr(interaction, "guild", None)
    )
    if setting_lines:
        embed.add_field(
            name="Settings",
            value=_truncate("\n".join(setting_lines)),
            inline=False,
        )

    binding_lines = await _bindings_block(
        guild_id, subsystem, getattr(interaction, "guild", None)
    )
    if binding_lines:
        embed.add_field(
            name="Channels & roles",
            value=_truncate("\n".join(binding_lines)),
            inline=False,
        )

    domain_lines = _domain_panels_block(subsystem)
    if domain_lines:
        embed.add_field(
            name="More options (buttons below)",
            value=_truncate("\n".join(domain_lines)),
            inline=False,
        )

    related = _related_commands_block(subsystem)
    if related:
        embed.add_field(
            name="Commands",
            value=", ".join(related),
            inline=False,
        )

    embed.set_footer(
        text="Use the menus below to change something — changes save right away.",
    )
    return embed


class _BackToHubButton(discord.ui.Button):
    def __init__(self) -> None:
        super().__init__(
            label="Back to Hub",
            style=discord.ButtonStyle.secondary,
            emoji="↩",
            custom_id="settings_subsystem.back_to_hub",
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


def attach_back_to_settings_button(
    view: discord.ui.View,
    author: discord.Member | discord.User,
    subsystem: str,
) -> None:
    """Append a "↩ Back to Settings" control to a sub-view opened from this panel.

    Thin wrapper around
    :func:`disbot.views.navigation.attach_back_button` — the parent
    builder constructs a fresh :class:`SubsystemSettingsView` on
    click so the embed reflects current setting / binding state.
    No-op if the view is already at the 25-component Discord cap
    (``attach_back_button`` logs and returns False in that case).
    """

    async def _build_settings_parent(
        interaction: discord.Interaction,
    ) -> tuple[discord.Embed, discord.ui.View]:
        new_view = SubsystemSettingsView(author, subsystem)
        embed = await build_subsystem_embed(interaction, subsystem)
        return embed, new_view

    attach_back_button(
        view,
        label="↩ Back to Settings",
        custom_id="settings:back",
        parent_builder=_build_settings_parent,
        row=4,
        error_message="Could not reload Settings — please try again.",
    )


class _OpenRelatedPanelButton(discord.ui.Button):
    """Route from a subsystem settings page to the related cog panel.

    At click time, look up the cog that owns the subsystem and call
    its :func:`build_help_menu_view` hook (the same hook the help
    menu uses).  When the cog or hook is missing, render a fallback
    embed listing the subsystem's entry_points so the operator can
    still discover the typed commands.
    """

    def __init__(self, subsystem: str) -> None:
        self.subsystem = subsystem
        super().__init__(
            label="Open Panel",
            emoji="🪟",
            style=discord.ButtonStyle.blurple,
            custom_id="settings_subsystem.open_panel",
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        from core.runtime.interaction_helpers import safe_defer, safe_edit

        if not await safe_defer(interaction):
            return
        bot = interaction.client
        cog = _resolve_cog_for_subsystem(bot, self.subsystem)
        hook = getattr(cog, "build_help_menu_view", None) if cog else None
        if not callable(hook):
            fallback = _build_no_panel_embed(self.subsystem)
            await safe_edit(interaction, embed=fallback, view=self.view)
            return
        try:
            sub_embed, sub_view = await hook(interaction)
        except Exception as exc:  # noqa: BLE001 — navigation must not crash panel
            logger.warning(
                "Settings → cog panel open failed (subsystem=%r): %s",
                self.subsystem,
                exc,
                exc_info=True,
            )
            embed = discord.Embed(
                title="Could not open that panel",
                description="Something went wrong opening it — please try again.",
                color=discord.Color.orange(),
            )
            await safe_edit(interaction, embed=embed, view=self.view)
            return
        attach_back_to_settings_button(sub_view, interaction.user, self.subsystem)
        await safe_edit(interaction, embed=sub_embed, view=sub_view)


def _resolve_cog_for_subsystem(bot: Any, subsystem: str) -> Any:
    """Find the cog matching ``subsystem`` by entry-point intersection.

    Delegates to :func:`cogs.help_cog._cog_for_subsystem` so the
    settings-to-cog navigation uses the exact same resolution logic
    the help menu uses — no parallel router.
    """
    try:
        from cogs.help_cog import _cog_for_subsystem
    except Exception:  # noqa: BLE001 — help cog must be loaded for this path
        return None
    try:
        return _cog_for_subsystem(bot, subsystem)
    except Exception:  # noqa: BLE001 — never crash navigation
        return None


def _build_no_panel_embed(subsystem: str) -> discord.Embed:
    """Fallback embed shown when no cog hook exists for the subsystem."""
    meta = SUBSYSTEMS.get(subsystem) or {}
    display = meta.get("display_name", subsystem)
    entry_points = list(meta.get("entry_points") or ())
    embed = discord.Embed(
        title=f"No separate panel for {display}",
        description=(
            "This feature has no panel of its own. Use the commands below "
            "to work with it."
        ),
        color=discord.Color.orange(),
    )
    if entry_points:
        embed.add_field(
            name="Commands",
            value=", ".join(f"`!{ep}`" for ep in entry_points),
            inline=False,
        )
    else:
        embed.add_field(
            name="Commands",
            value="*(none)*",
            inline=False,
        )
    embed.set_footer(text="Click ↩ Back to Hub to return to Settings.")
    return embed


# ---------------------------------------------------------------------------
# S6 edit + reset selects.  Dispatch to the widget appropriate for the
# SettingSpec.value_type / allowed_values shape.  See the per-widget
# modules under :mod:`views.settings.edit_*` for the mutation paths.
# ---------------------------------------------------------------------------


def _editable_specs(subsystem: str) -> list:
    """Return SettingSpec instances we can edit (subset that has a settings_key)."""
    from core.runtime.subsystem_schema import get_schema

    schema = get_schema(subsystem)
    if schema is None:
        return []
    return [s for s in schema.settings if s.settings_key and not s.own_screen]


async def dispatch_edit_setting(
    interaction: discord.Interaction,
    subsystem: str,
    name: str,
) -> None:
    """Open the edit widget for ``subsystem.name`` keyed off the SettingSpec.

    Dispatch by explicit ``input_hint`` first (PR #7): bool toggles directly;
    int/float/str-without-allowed_values pop a modal; str-with-allowed_values
    shows an enum select view.  Module-level (not a closure) so the routing is
    unit-testable without the windowed-select machinery.
    """
    from core.runtime.subsystem_schema import get_schema
    from services.settings_resolution import resolve_setting

    schema = get_schema(subsystem)
    spec = None
    if schema is not None:
        for s in schema.settings:
            if s.name == name:
                spec = s
                break
    if spec is None:
        await interaction.response.send_message(
            f"❌ Unknown setting **{setting_label(name)}**.",
            ephemeral=True,
        )
        return

    guild_id = interaction.guild_id
    current = spec.default
    if guild_id is not None:
        resolution = await resolve_setting(guild_id, subsystem, name)
        if resolution is not None:
            current = resolution.value

    parent_msg = SourcePanel(interaction)

    # Dispatch by explicit input_hint first (PR #7); fall through
    # to the value_type / allowed_values rules so settings that
    # don't opt into the new modes keep their existing widget.
    hint = (spec.input_hint or "").strip().lower()
    if hint == "channel":
        from views.settings.edit_channel import ChannelSettingSelectView

        widget = ChannelSettingSelectView(subsystem, name, parent_msg)
        await interaction.response.send_message(
            f"Pick a channel for **{setting_label(name)}** "
            f"(now: {plain_value(current, 'channel')}):",
            view=widget,
            ephemeral=True,
        )
        return
    if hint == "role":
        from views.settings.edit_role import RoleSettingSelectView

        widget = RoleSettingSelectView(subsystem, name, parent_msg)
        await interaction.response.send_message(
            f"Pick a role for **{setting_label(name)}** "
            f"(now: {plain_value(current, 'role')}):",
            view=widget,
            ephemeral=True,
        )
        return
    if hint == "numeric_presets" and spec.presets:
        from views.settings.edit_number_presets import NumericPresetsView

        widget = NumericPresetsView(
            subsystem=subsystem,
            setting_name=name,
            value_type=spec.value_type,
            current_value=current,
            default_value=spec.default,
            presets=spec.presets,
            parent_message=parent_msg,
        )
        await interaction.response.send_message(
            f"Pick a value for **{setting_label(name)}** "
            f"(now: {plain_value(current)}, default: {plain_value(spec.default)}):",
            view=widget,
            ephemeral=True,
        )
        return

    # Default routing — unchanged from S6.
    if spec.value_type is bool:
        from views.settings.edit_boolean import toggle_setting

        await toggle_setting(interaction, subsystem, name, parent_msg)
        return
    if spec.value_type is str and spec.allowed_values:
        from views.settings.edit_enum import build_enum_select_view

        widget = build_enum_select_view(
            interaction.user,
            subsystem,
            name,
            spec.allowed_values,
            current,
            parent_msg,
        )
        await interaction.response.send_message(
            f"Pick a new value for **{setting_label(name)}**:",
            view=widget,
            ephemeral=True,
        )
        return
    if spec.value_type is int or spec.value_type is float:
        from views.settings.edit_number import NumberSettingModal

        modal = NumberSettingModal(
            subsystem,
            name,
            spec.value_type,
            current,
            spec.default,
            parent_msg,
        )
        await interaction.response.send_modal(modal)
        return
    # Free-form string.
    from views.settings.edit_text import TextSettingModal

    modal = TextSettingModal(subsystem, name, current, spec.default, parent_msg)
    await interaction.response.send_modal(modal)


def _attach_edit_select(view: discord.ui.View, subsystem: str, specs: list) -> None:
    """Attach the windowed "edit a setting" picker to ``view``.

    Picking a setting dispatches via :func:`dispatch_edit_setting`.  The
    editable-spec list can exceed Discord's 25-option cap, so the options are
    *windowed* (◀/▶ nav) rather than front-truncated (the #1040 class).
    """
    from views.settings.edit_binding import humanize

    options = [
        discord.SelectOption(
            label=humanize(spec.name)[:100],
            value=spec.name,
            description=_option_hint(spec),
        )
        for spec in specs
    ]

    async def _on_pick(interaction: discord.Interaction, values: list[str]) -> None:
        await dispatch_edit_setting(interaction, subsystem, values[0] if values else "")

    attach_windowed_select(
        view,
        options,
        _on_pick,
        placeholder="Change a setting…",
        select_row=1,
        nav_row=4,
    )


def _attach_reset_select(view: discord.ui.View, subsystem: str, specs: list) -> None:
    """Attach the windowed "reset a setting" picker to ``view`` (#1040 class)."""
    from views.settings.edit_binding import humanize

    options = [
        discord.SelectOption(
            label=f"Reset {humanize(spec.name)}"[:100],
            value=spec.name,
            description=f"Default: {_plain_default(spec)}"[:100],
        )
        for spec in specs
    ]

    async def _on_pick(interaction: discord.Interaction, values: list[str]) -> None:
        from views.settings.reset_button import reset_setting

        name = values[0] if values else ""
        await reset_setting(interaction, subsystem, name, SourcePanel(interaction))

    attach_windowed_select(
        view,
        options,
        _on_pick,
        placeholder="Reset a setting to its default…",
        select_row=2,
        nav_row=4,
    )


def _option_hint(spec: Any) -> str | None:
    """Select-option description: the spec's own hint, else a plain type."""
    hint = (getattr(spec, "hint", "") or "").strip()
    if hint:
        return textwrap.shorten(hint, 100, placeholder="…")
    if spec.value_type is bool:
        return "On / off switch"
    if spec.value_type in (int, float):
        return "A number"
    return None


def _plain_default(spec: Any) -> str:
    if spec.value_type is bool:
        return "On" if spec.default else "Off"
    if spec.default in (None, ""):
        return "not set"
    return str(spec.default)


def _attach_binding_select(view: discord.ui.View, subsystem: str) -> None:
    """Attach "Change a channel or role…" (row 3) when the subsystem declares
    editable bindings. Before this the page only *listed* bindings, so log
    channels, the level-up channel, the economy log etc. had to be changed
    through each feature's own command.
    """
    from views.settings.edit_binding import (
        dispatch_edit_binding,
        editable_bindings,
        humanize,
    )

    specs = editable_bindings(subsystem)
    if not specs:
        return
    options = [
        discord.SelectOption(
            label=humanize(spec.name)[:100],
            value=spec.name,
            description=_option_hint(spec),
        )
        for spec in specs
    ]

    async def _on_pick(interaction: discord.Interaction, values: list[str]) -> None:
        await dispatch_edit_binding(interaction, subsystem, values[0] if values else "")

    attach_windowed_select(
        view,
        options,
        _on_pick,
        placeholder="Change a channel or role…",
        select_row=3,
        nav_row=4,
    )


class _OpenDomainPanelButton(discord.ui.Button):
    """Open one declared domain-config panel (``DomainPanelSpec``).

    Uses the panel's ``opener`` when declared; otherwise the owning cog's
    ``build_help_menu_view`` hook (the same route the Help menu uses).
    """

    def __init__(self, subsystem: str, panel: Any) -> None:
        super().__init__(
            label=str(panel.name)[:80],
            emoji="🪟",
            style=discord.ButtonStyle.blurple,
            row=0,
        )
        self.subsystem = subsystem
        self.opener = getattr(panel, "opener", "") or ""

    async def callback(self, interaction: discord.Interaction) -> None:
        from core.runtime.interaction_helpers import safe_defer, safe_edit

        if not await safe_defer(interaction):
            return
        try:
            if self.opener:
                build = _resolve_opener(self.opener)
                sub_embed, sub_view = await build(interaction)
            else:
                cog = _resolve_cog_for_subsystem(interaction.client, self.subsystem)
                hook = getattr(cog, "build_help_menu_view", None) if cog else None
                if not callable(hook):
                    await safe_edit(
                        interaction,
                        embed=_build_no_panel_embed(self.subsystem),
                        view=self.view,
                    )
                    return
                sub_embed, sub_view = await hook(interaction)
        except Exception as exc:  # noqa: BLE001 — navigation must not crash panel
            logger.warning(
                "Settings → domain panel open failed (subsystem=%r, opener=%r): %s",
                self.subsystem,
                self.opener,
                exc,
                exc_info=True,
            )
            embed = discord.Embed(
                title="Could not open that panel",
                description="Something went wrong opening it — please try again.",
                color=discord.Color.orange(),
            )
            await safe_edit(interaction, embed=embed, view=self.view)
            return
        attach_back_to_settings_button(sub_view, interaction.user, self.subsystem)
        await safe_edit(interaction, embed=sub_embed, view=sub_view)


def _resolve_opener(path: str) -> Any:
    """``"module.path:function"`` → the function (import at click time)."""
    import importlib

    module_name, _, attr = path.partition(":")
    return getattr(importlib.import_module(module_name), attr)


class SubsystemSettingsView(HubView):
    """Per-subsystem panel: settings embed + edit/reset selects + channel/role
    picker + one button per declared domain panel (or the cog panel link).
    """

    def __init__(self, author: Any, subsystem: str) -> None:
        from core.runtime.subsystem_schema import get_schema
        from views.settings.open_settings import SETTINGS_NATIVE_SUBSYSTEMS

        super().__init__(author)
        self.subsystem = subsystem
        self.add_item(_BackToHubButton())
        schema = get_schema(subsystem)
        panels = tuple(schema.domain_panels) if schema is not None else ()
        if panels:
            # Row 0 holds Back + up to four panel buttons (Discord's five-per-row).
            for index, panel in enumerate(panels):
                if index >= _MAX_PANEL_BUTTONS:
                    logger.warning(
                        "settings page %r: >%d domain panels", subsystem, index
                    )
                    break
                self.add_item(_OpenDomainPanelButton(subsystem, panel))
        elif subsystem not in SETTINGS_NATIVE_SUBSYSTEMS:
            # Settings-native features' panels are a summary pointing back
            # here — offering "Open Panel" would send the owner in a circle.
            self.add_item(_OpenRelatedPanelButton(subsystem))
        specs = _editable_specs(subsystem)
        if specs:
            _attach_edit_select(self, subsystem, specs)
            _attach_reset_select(self, subsystem, specs)
        _attach_binding_select(self, subsystem)


__all__ = [
    "SubsystemSettingsView",
    "attach_back_to_settings_button",
    "build_subsystem_embed",
]

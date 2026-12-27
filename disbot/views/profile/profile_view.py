"""``/myprofile``: how My SuperBot opens, and the page with all your choices.

The front page is :mod:`views.profile.home`. The choices come from the participation
registry (:func:`core.runtime.participation_schema.all_schemas`), so a feature that
registers one appears here by itself. This module only reads: every write is in
:mod:`views.profile.editor`.
"""

from __future__ import annotations

import logging

import discord

from core.runtime import participation_schema
from core.runtime.interaction_helpers import safe_defer, safe_edit
from core.runtime.participation_schema import ParticipationSchema
from utils.subsystem_registry import SUBSYSTEMS
from utils.ui_constants import INFO_COLOR
from utils.user_config_accessors import (
    ParticipationState,
    VisibilityState,
    get_participation,
    get_preference,
    get_visibility,
    is_subscribed,
    preference_key,
)
from views.base import BaseView
from views.navigation import help_nav_attachments
from views.profile.menu import Connections, PersonalPage, account_embed

logger = logging.getLogger("bot.views.profile")

_PARTICIPATION_LABEL = {
    ParticipationState.OPTED_IN: "✅ opted in",
    ParticipationState.OPTED_OUT: "🚫 opted out",
    ParticipationState.NOT_SET: "—  not set (default)",
}

_VISIBILITY_LABEL = {
    VisibilityState.PUBLIC: "🌐 public",
    VisibilityState.HIDDEN: "🙈 hidden",
    VisibilityState.DEFAULT: "—  default",
}


def _subsystem_display(subsystem: str) -> str:
    entry = SUBSYSTEMS.get(subsystem, {})
    emoji = entry.get("emoji", "•")
    name = entry.get("display_name", subsystem.replace("_", " ").title())
    return f"{emoji} {name}"


def _on_off(value: bool) -> str:
    return "on" if value else "off"


def has_participation(schema: ParticipationSchema) -> bool:
    """Whether there is anything to opt in to, beyond how things look."""
    return bool(
        schema.subscriptions
        or schema.visibility_intents
        or schema.notification_intents,
    )


async def _subsystem_section(
    user_id: int,
    guild_id: int,
    subsystem: str,
    schema,
) -> str:
    """What this member chose for one feature."""
    lines: list[str] = []

    state = await get_participation(user_id, guild_id, subsystem)
    if has_participation(schema):
        lines.append(f"**Participation:** {_PARTICIPATION_LABEL[state]}")

    for spec in schema.subscriptions:
        # A subscription requiring opt-in is effectively off until chosen,
        # regardless of its declared default_enabled.
        effective_default = spec.default_enabled and not spec.requires_optin
        enabled = await is_subscribed(
            user_id,
            guild_id,
            subsystem,
            spec.name,
            default=effective_default,
        )
        mark = "✅" if enabled else "⬜"
        lines.append(
            f"{mark} {spec.description}  *(default {_on_off(effective_default)})*",
        )

    for spec in schema.preference_specs:
        result = await get_preference(
            user_id,
            guild_id,
            preference_key(subsystem, spec.name),
            default=spec.default,
        )
        value = result.value if result.found else spec.default
        if spec.value_type is participation_schema.PreferenceValueType.MENU:
            from services.member_menu import Choices

            saved = Choices.parse(value)
            lines.append(
                f"Menus · {len(saved.pins)} pinned · {len(saved.hidden)} hidden"
            )
            continue
        if isinstance(value, bool):
            value = _on_off(value)
        if spec.value_labels and value in spec.allowed_values:
            value = spec.value_labels[spec.allowed_values.index(value)]
        suffix = "" if result.found else "  *(default)*"
        lines.append(f"⚙️ {spec.description}: **{value}**{suffix}")

    if schema.visibility_intents:
        visibility = await get_visibility(user_id, guild_id, subsystem)
        lines.append(f"**Visibility:** {_VISIBILITY_LABEL[visibility]}")

    return "\n".join(lines)


async def build_choices_embed(
    user: discord.abc.User,
    guild_id: int,
) -> discord.Embed:
    """One section for each feature with something to choose, with its default."""
    embed = discord.Embed(
        title="⚙️ My choices · this server",
        description=(
            "Only you see this page. Your public member card is /profile. "
            "A connected BTD6 account counts in every server."
        ),
        color=INFO_COLOR,
    )
    schemas = participation_schema.all_schemas()
    if not schemas:
        embed.add_field(
            name="No participation-aware features yet",
            value=(
                "No subsystem on this server has registered a per-user "
                "participation surface. Nothing to show — check back as "
                "features come online."
            ),
            inline=False,
        )
        return embed

    for subsystem in sorted(schemas):
        section = await _subsystem_section(
            user.id,
            guild_id,
            subsystem,
            schemas[subsystem],
        )
        embed.add_field(
            name=_subsystem_display(subsystem),
            value=section or "*(nothing to configure)*",
            inline=False,
        )

    embed.set_footer(text="Press Change something to choose differently.")
    return embed


class ChoicesPage(PersonalPage):
    """Everything this member can choose here, and the way to change it."""

    @discord.ui.button(label="Change something", style=discord.ButtonStyle.primary)
    async def manage(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        # The editor owns every write; this page only reads.
        from views.profile.editor import ProfileEditorHomeView

        editor = ProfileEditorHomeView(interaction.user, interaction.guild_id or 0)
        await interaction.response.edit_message(
            embed=editor.build_embed(), view=editor, attachments=[]
        )

    @discord.ui.button(label="BTD6 account")
    async def account(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await interaction.response.edit_message(
            embed=account_embed(), view=Connections(interaction.user), attachments=[]
        )


async def show_choices(interaction: discord.Interaction) -> None:
    if not await safe_defer(interaction):
        return
    embed = await build_choices_embed(interaction.user, interaction.guild_id or 0)
    await safe_edit(
        interaction, embed=embed, view=ChoicesPage(interaction.user), attachments=[]
    )


async def open_personal(interaction: discord.Interaction) -> None:
    """Always create a separate ephemeral message before reading personal data."""
    from core.runtime import usage

    with usage.direct(interaction, "personal.open") as event:
        guild_id = interaction.guild_id
        if (
            not guild_id
            or interaction.response.is_done()
            or not await safe_defer(interaction, ephemeral=True, thinking=True)
        ):
            event.outcome = "unavailable"
            return
        from views.profile.home import build_home

        try:
            embed, view = await build_home(interaction)
        except Exception:
            logger.exception("my_superbot: could not open")
            event.outcome = "error"
            await interaction.edit_original_response(
                content="I couldn't open My SuperBot. Try /myprofile again."
            )
            return
        view.message = await interaction.edit_original_response(
            embed=embed, view=view, attachments=help_nav_attachments(view)
        )


class PersonalLauncher(BaseView):
    """The public message never carries a profile or its attachments."""

    def __init__(self, author: discord.Member | discord.User, guild_id: int) -> None:
        super().__init__(author)
        self.guild_id = guild_id

    @discord.ui.button(label="My SuperBot", style=discord.ButtonStyle.primary)
    async def open_button(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        if (
            interaction.guild_id != self.guild_id
            or interaction.user.id != self._author.id
        ):
            await interaction.response.send_message(
                "Use /myprofile to open your own settings.", ephemeral=True
            )
            return
        await open_personal(interaction)

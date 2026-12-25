"""Read-only ``/myprofile`` card — a schema-driven per-user profile view.

Composes the typed read accessors (:mod:`utils.user_config_accessors`) over
the per-user participation registry
(:func:`core.runtime.participation_schema.all_schemas`): one section per
registered subsystem showing the user's participation state, subscriptions,
preferences, and visibility — every value labelled with its declared default
(the Q-0058 "show the default" idiom). Schema-driven: a new subsystem that
registers a ``ParticipationSchema`` appears here with zero changes to this
file.

PR A is **read-only** — zero writes, no mutation imports (pinned by an AST
test). The owner-locked ephemeral :class:`ProfileHomeView` is the shell PR B
extends with the self-service toggles (each routed through the audited
``ParticipationMutationPipeline``). For now it carries a single read-only
**Refresh** button that re-renders from the accessors.

Layering: a view may import ``utils`` / ``core`` / ``services`` but **never**
``cogs`` (the hard rule). This module reads through the accessors + the
schema registry only.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

import discord

from core.runtime import participation_schema
from core.runtime.participation_schema import ParticipationSchema
from utils.profile_render import render_profile_card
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

# The hero-image attachment filename; the embed references it via
# ``attachment://`` so the rendered card sits at the top of the profile card.
_CARD_FILENAME = "profile.png"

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
) -> tuple[str, ParticipationState]:
    """Render one subsystem's lines + return its participation state.

    Returning the state lets :func:`_gather_profile` tally engagement for the
    hero card in the **same** DB pass that builds the embed — no second round
    of ``get_participation`` calls.
    """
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

    return "\n".join(lines), state


@dataclass(frozen=True)
class ProfileSummary:
    """Headline engagement numbers for the hero card (one DB pass).

    *features* is how many participation-aware subsystems exist on the server;
    *opted_in* is how many the viewer has explicitly opted into.
    """

    features: int
    opted_in: int


async def _gather_profile(
    user: discord.abc.User,
    guild_id: int,
) -> tuple[discord.Embed, ProfileSummary]:
    """Build the profile embed and engagement summary in a single pass.

    The single data-gathering seam: :func:`build_profile_embed` (which keeps
    its embed-only signature for callers/tests) and :func:`build_profile_card`
    (which also needs the tally for the rendered card) both route through here,
    so the embed and the card can never disagree and the participation lookups
    run once.
    """
    embed = discord.Embed(
        title=f"👤 My SuperBot · {user.display_name}",
        description=(
            "Only you can see this card. Your choices apply in this server. "
            "Your public member card is /profile. BTD6 connections apply across servers."
        ),
        color=INFO_COLOR,
    )
    embed.set_thumbnail(url=user.display_avatar.url)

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
        return embed, ProfileSummary(features=0, opted_in=0)

    opted_in = 0
    for subsystem in sorted(schemas):
        section, state = await _subsystem_section(
            user.id,
            guild_id,
            subsystem,
            schemas[subsystem],
        )
        if state == ParticipationState.OPTED_IN:
            opted_in += 1
        embed.add_field(
            name=_subsystem_display(subsystem),
            value=section or "*(nothing to configure)*",
            inline=False,
        )

    embed.set_footer(text="Tap ⚙️ Manage settings to opt in/out and set preferences.")
    return embed, ProfileSummary(features=len(schemas), opted_in=opted_in)


async def build_profile_embed(
    user: discord.abc.User,
    guild_id: int,
) -> discord.Embed:
    """Compose the read-only profile card for ``user`` in ``guild_id``.

    Iterates the registered participation schemas alphabetically; each
    becomes one embed field. With no registrants (or an empty schema) the
    card renders an honest empty state rather than a blank embed.
    """
    embed, _summary = await _gather_profile(user, guild_id)
    return embed


async def build_profile_card(
    user: discord.abc.User,
    guild_id: int,
) -> tuple[discord.Embed, discord.File | None]:
    """The embed plus a rendered hero-card image attachment (or ``None``).

    The image-as-screen upgrade: the same schema-driven embed gains a designed
    hero card with a private settings label. Opting in is never a goal or
    progress metric. When Pillow is unavailable the
    renderer returns ``None`` and we keep the embed exactly as before — the
    card is strictly additive, never a regression.
    """
    embed, summary = await _gather_profile(user, guild_id)

    png = render_profile_card(
        display_name=user.display_name,
        subtitle="My SuperBot",
        stats=[
            ("Features", str(summary.features)),
            ("Settings", "Private"),
        ],
        progress=None,
        footer="SuperBot · /myprofile",
    )
    if png is None:
        return embed, None

    embed.set_image(url=f"attachment://{_CARD_FILENAME}")
    return embed, discord.File(io.BytesIO(png), filename=_CARD_FILENAME)


class ProfileHomeView(BaseView):
    """Owner-locked ephemeral profile card (read-only shell for PR B).

    Self-service authority is being yourself: the card is always scoped to
    the invoking user (no member parameter), so the owner-lock from
    :class:`BaseView` is the whole access model for PR A. PR B adds the
    write controls; until then the only control is a read-only refresh.
    """

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int,
    ) -> None:
        super().__init__(author)
        self._guild_id = guild_id

    async def render_embed(self) -> discord.Embed:
        return await build_profile_embed(self._author, self._guild_id)

    async def render_card(self) -> tuple[discord.Embed, discord.File | None]:
        """Embed + hero-card image attachment (``None`` file = render fallback)."""
        return await build_profile_card(self._author, self._guild_id)

    @discord.ui.button(label="My adventures", row=2)
    async def adventures(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        from views.adventure.menu import show_adventures
        from views.profile.menu import catalog

        if "game:adventure" not in await catalog(interaction):
            await interaction.response.send_message(
                "Adventures are unavailable here. Try /help in a games channel.",
                ephemeral=True,
            )
            return
        await show_adventures(interaction)

    @discord.ui.button(label="Quick tour", row=2)
    async def tour(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        from views.profile.menu import PersonalPage

        if not interaction.message or not interaction.message.flags.ephemeral:
            await interaction.response.send_message(
                "Reopen /myprofile privately.", ephemeral=True
            )
            return
        await interaction.response.edit_message(
            embed=discord.Embed(
                title="Quick tour",
                description=(
                    "**Find a game**\nOpen My menu, then Games. Use Customize to pin up to five favorites or restore hidden items.\n\n"
                    "**Come back later**\nUse My adventures to find your game and its original message. Opening the list never takes a turn.\n\n"
                    "**Choose what to share**\nPrivacy & Data has ranks, wallet sharing, game invitations and layout. Under XP & Levels, choose Change a preference to silence level-ups. "
                    "Enter a player key only in the BTD6 account form.\n\n"
                    "Return with /myprofile anytime. This tour changes nothing."
                ),
            ),
            attachments=[],
            view=PersonalPage(interaction.user),
        )

    @discord.ui.button(label="My menu", style=discord.ButtonStyle.primary, row=0)
    async def menu(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        from views.profile.menu import show_menu

        await show_menu(interaction)

    @discord.ui.button(label="Customize", row=0)
    async def customize(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        from views.profile.menu import show_menu

        await show_menu(interaction, editing=True)

    @discord.ui.button(label="Privacy & Data", row=0)
    async def privacy(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        from views.profile.menu import PrivacyPage

        embed = discord.Embed(
            title="Privacy & Data · this server",
            description=(
                "**Public** · Your member card can show your name, join time, account year, title, level and rank. "
                "Hide on Leaderboard to omit your title, level and rank from public cards. "
                "Wallet lookups are private unless you allow others to check your total. Old posts, rankings and other game results may still show amounts.\n\n"
                "**Your choices** · Hiding a menu only changes shortcuts. Visibility controls who sees scores. "
                "Participation and subscriptions affect individual features. Changes are recorded for audit.\n\n"
                "**Records** · The bot keeps progress, transactions and settings by server. Leaving or opting out "
                "does not guarantee deletion. Ask server staff about access or removal. Moderation records and backups may remain.\n\n"
                "**External services** · AI requests may include recent messages. Keep private details out of chat. "
                "Manage your cross-server game key under BTD6 account."
            ),
        )
        await interaction.response.edit_message(
            embed=embed, view=PrivacyPage(interaction.user), attachments=[]
        )

    @discord.ui.button(label="BTD6 account", row=1)
    async def account(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        from views.profile.menu import Connections

        embed = discord.Embed(
            title="Connected accounts · BTD6",
            description=(
                "An Open Access Key lets SuperBot request your game stats from Ninja Kiwi. "
                "In BTD6 open **Settings → Account → Open Data API** and generate a key.\n\n"
                "Enter it only in the private form. Choose **Remember my key** on the result to store it "
                "in the bot database for your Discord account across servers. Remembering another key replaces it. "
                "Disconnect removes the saved copy, not backups or the key at Ninja Kiwi.\n\n"
                "Shared it by mistake? Remove the post and replace the key in BTD6. "
                "Use BTD6 → My Stats to look up a saved account."
            ),
        )
        await interaction.response.edit_message(
            embed=embed, view=Connections(interaction.user), attachments=[]
        )

    @discord.ui.button(label="🔄 Refresh", style=discord.ButtonStyle.secondary, row=1)
    async def refresh(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        embed, file = await self.render_card()
        # ``attachments`` must be set explicitly on edit: pass the freshly
        # rendered card, or an empty list to drop any prior image when the
        # renderer is unavailable.
        await interaction.response.edit_message(
            embed=embed,
            view=self,
            attachments=[file] if file is not None else [],
        )

    @discord.ui.button(
        label="⚙️ Manage settings", style=discord.ButtonStyle.primary, row=1
    )
    async def manage(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        """Open the self-service editor (PR B).

        Pure navigation — this card stays read-only (no mutation import); the
        editor module owns every write through the audited pipeline. The lazy
        import keeps the card builder's import surface mutation-free.
        """
        from views.profile.editor import ProfileEditorHomeView

        editor = ProfileEditorHomeView(self._author, self._guild_id)
        # The editor has no hero image, so clear the card explicitly — otherwise
        # Discord keeps the prior attachment and the profile card lingers as a
        # stray image under the settings panel (same contract as ``refresh``).
        await interaction.response.edit_message(
            embed=editor.build_embed(),
            view=editor,
            attachments=[],
        )


async def open_personal(interaction: discord.Interaction) -> None:
    """Always create a separate ephemeral message before reading personal data."""
    from core.runtime import usage
    from core.runtime.interaction_helpers import safe_defer

    with usage.direct(interaction, "personal.open") as event:
        guild_id = interaction.guild_id
        if (
            not guild_id
            or interaction.response.is_done()
            or not await safe_defer(interaction, ephemeral=True, thinking=True)
        ):
            event.outcome = "unavailable"
            return
        view = ProfileHomeView(interaction.user, guild_id)
        try:
            embed, file = await view.render_card()
        except Exception:
            event.outcome = "error"
            await interaction.edit_original_response(
                content="I couldn't load your settings. Try /myprofile again."
            )
            return
        view.message = await interaction.edit_original_response(
            embed=embed, view=view, attachments=[file] if file else []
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

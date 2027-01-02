"""Features per channel — where each feature may be used.

Stages ``SetupOperation(kind="set_cog_routing", ...)`` drafts.  The
runtime resolver :func:`services.command_routing.is_cog_enabled`
walks ``channel → category → server → default-true`` so a fresh guild
(no policy rows) gets every cog enabled — routing only restricts.

UX mirrors the cleanup section: operator picks a scope (guild
default / category override / channel override), picks a cog from the
SUBSYSTEMS registry, picks Enable or Disable, and the pick stages a
``set_cog_routing`` op.  Final Review's dispatcher routes the staged
op through :func:`services.command_routing.set_policy` and emits
``audit.action_recorded`` for visibility in the audit channel.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord

from services import setup_draft, setup_session
from services.command_routing import ALWAYS_ON
from services.setup_operations import SetupOperation
from services.setup_sections import REGISTRY, SetupSection
from utils.subsystem_registry import SUBSYSTEMS
from views.base import BaseView
from views.paginated_select import PaginatedSelectView
from views.setup.picker import can_stage, finish_picker, show_picker

if TYPE_CHECKING:
    from views.setup.hub import SetupHubView

logger = logging.getLogger("bot.views.setup.sections.cog_routing")

SLUG = "cog_routing"


SCOPE_OPTIONS: list[discord.SelectOption] = [
    discord.SelectOption(
        label="Whole server",
        value="guild",
        description="Turn a feature on or off everywhere.",
        emoji="🌐",
    ),
    discord.SelectOption(
        label="One category",
        value="category",
        description="All its channels, except those with their own choice.",
        emoji="📁",
    ),
    discord.SelectOption(
        label="One channel",
        value="channel",
        description="Only this channel; it wins over the other two.",
        emoji="📡",
    ),
]


# Discord caps a single select at 25 options, so the operator-visible cog list
# is paged into windows of this size by the shared ``PaginatedSelectView`` rather than truncated.
_COG_PAGE_SIZE = 25


def _operator_visible_cogs() -> list[str]:
    """Return every feature that can be turned off per channel.

    The full sorted list — once this crossed Discord's 25-option select limit
    the previous ``[:25]`` truncation silently dropped routable cogs
    (``moderation``/``role``/``settings``/``xp``/…). ``_build_cog_pick_view`` paginates
    the list into ≤25-option windows instead, so every visible cog stays
    reachable.
    """
    visible = [
        name
        for name, meta in SUBSYSTEMS.items()
        if meta.get("visibility_mode", "normal") != "internal" and name not in ALWAYS_ON
    ]
    visible.sort()
    return visible


def _cog_options(cog_names: list[str]) -> list[discord.SelectOption]:
    """Build Discord SelectOption entries for one page of visible cogs."""
    options: list[discord.SelectOption] = []
    for name in cog_names:
        meta = SUBSYSTEMS.get(name, {})
        label = meta.get("display_name", name)[:100]
        description = (meta.get("description") or "")[:100] or None
        options.append(
            discord.SelectOption(
                label=label,
                value=name,
                description=description,
                emoji=meta.get("emoji"),
            ),
        )
    return options


def _name(cog_name: str) -> str:
    return str(SUBSYSTEMS.get(cog_name, {}).get("display_name", cog_name))


def _place(scope_kind: str, scope_name: str) -> str:
    if scope_kind == "guild":
        return "in the whole server"
    if scope_kind == "category":
        return f"in the category {scope_name}"
    return f"in #{scope_name}"


def _label(cog_name: str, scope_kind: str, scope_name: str, *, enabled: bool) -> str:
    """What one choice does, as the review list shows it."""
    state = "on" if enabled else "off"
    return f"{_name(cog_name)}: {state} {_place(scope_kind, scope_name)}"


# ---------------------------------------------------------------------------
# Embed
# ---------------------------------------------------------------------------


def build_cog_routing_embed() -> discord.Embed:
    embed = discord.Embed(
        title="🧭 Features per channel",
        description=(
            "Choose where each feature may be used. By default everything is "
            "on everywhere. A choice for one channel wins over its category, "
            "and that wins over the whole server.\n\n"
            "Where a feature is off, its commands and buttons say so and it "
            "disappears from Help. Turning off **Games**, **Community** or "
            "**Utility** covers everything in that group. Automatic protection "
            "against bad messages keeps working everywhere.\n\n"
            "Nothing changes until you confirm in Check changes."
        ),
        color=discord.Color.blurple(),
    )
    embed.add_field(
        name="How to use",
        value=(
            "1. Pick the whole server, a category or a channel.\n"
            "2. Pick the feature.\n"
            "3. Turn it on or off."
        ),
        inline=False,
    )
    embed.set_footer(text="Help, Settings and Administration always stay on.")
    return embed


# ---------------------------------------------------------------------------
# Enable / Disable selection
# ---------------------------------------------------------------------------


class _EnableDisableSelect(discord.ui.Select):
    """Final step — flips the cog enabled flag and stages the op."""

    def __init__(
        self,
        *,
        scope_kind: str,
        scope_id: int | None,
        scope_name: str,
        cog_name: str,
    ) -> None:
        super().__init__(
            placeholder=f"{_name(cog_name)}: on or off?",
            min_values=1,
            max_values=1,
            options=[
                discord.SelectOption(label="On", value="enable", emoji="✅"),
                discord.SelectOption(label="Off", value="disable", emoji="🚫"),
            ],
        )
        self._scope_kind = scope_kind
        self._scope_id = scope_id
        self._scope_name = scope_name
        self._cog_name = cog_name

    async def callback(self, interaction: discord.Interaction) -> None:
        enabled = self.values[0] == "enable"
        await _stage_cog_routing(
            interaction,
            picker=self.view,
            scope_kind=self._scope_kind,
            scope_id=self._scope_id,
            scope_name=self._scope_name,
            cog_name=self._cog_name,
            enabled=enabled,
        )


def _build_cog_pick_view(
    user: discord.Member | discord.User,
    *,
    scope_kind: str,
    scope_id: int | None,
    scope_name: str,
) -> PaginatedSelectView:
    """Paged cog picker — one ≤25-option select plus Prev/Next nav.

    The full operator-visible cog list is windowed by the shared
    :class:`~views.paginated_select.PaginatedSelectView` so every routable cog
    stays reachable (previously the list was truncated to 25 and silently
    dropped everything past it — the #1040 class). Picking a cog opens the
    Enable/Disable step.
    """
    options = _cog_options(_operator_visible_cogs())

    async def _on_cog_picked(
        interaction: discord.Interaction,
        values: list[str],
    ) -> None:
        if not values:
            await interaction.response.send_message(
                "There is nothing to choose here.",
                ephemeral=True,
            )
            return
        cog = values[0]
        view = BaseView(interaction.user, public=False, timeout=120)
        view.add_item(
            _EnableDisableSelect(
                scope_kind=scope_kind,
                scope_id=scope_id,
                scope_name=scope_name,
                cog_name=cog,
            ),
        )
        await show_picker(
            interaction,
            parent=features,
            view=view,
            embed=discord.Embed(
                title=f"Turn {_name(cog)} on or off for this selection?"
            ),
        )

    features = PaginatedSelectView(
        user,
        options,
        _on_cog_picked,
        placeholder="Pick a feature…",
        page_size=_COG_PAGE_SIZE,
        timeout=120,
    )
    return features


# ---------------------------------------------------------------------------
# Scope-picker view
# ---------------------------------------------------------------------------


class _CategoryPickSelect(discord.ui.ChannelSelect):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Pick a category…",
            channel_types=[discord.ChannelType.category],
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        picked = self.values[0]
        view = _build_cog_pick_view(
            interaction.user,
            scope_kind="category",
            scope_id=picked.id,
            scope_name=picked.name,
        )
        await show_picker(
            interaction,
            parent=self.view,
            view=view,
            embed=discord.Embed(title="Choose a feature for this selection."),
        )


class _ChannelPickSelect(discord.ui.ChannelSelect):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Pick a channel…",
            channel_types=[discord.ChannelType.text],
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        picked = self.values[0]
        view = _build_cog_pick_view(
            interaction.user,
            scope_kind="channel",
            scope_id=picked.id,
            scope_name=picked.name,
        )
        await show_picker(
            interaction,
            parent=self.view,
            view=view,
            embed=discord.Embed(title="Choose a feature for this selection."),
        )


class _ScopeSelect(discord.ui.Select):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Where?",
            min_values=1,
            max_values=1,
            options=SCOPE_OPTIONS,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        scope = self.values[0]
        if scope == "guild":
            view = _build_cog_pick_view(
                interaction.user,
                scope_kind="guild",
                scope_id=None,
                scope_name="guild",
            )
            await show_picker(
                interaction,
                parent=self.view,
                view=view,
                embed=discord.Embed(title="Pick a feature for the whole server:"),
            )
            return
        if scope == "category":
            view = BaseView(interaction.user, public=False, timeout=120)
            view.add_item(_CategoryPickSelect())
            await show_picker(
                interaction,
                parent=self.view,
                view=view,
                embed=discord.Embed(title="Pick a category:"),
            )
            return
        if scope == "channel":
            view = BaseView(interaction.user, public=False, timeout=120)
            view.add_item(_ChannelPickSelect())
            await show_picker(
                interaction,
                parent=self.view,
                view=view,
                embed=discord.Embed(title="Pick a channel:"),
            )
            return


class _RoutingProfileSelect(discord.ui.Select):
    """Batch picker: apply a named cog-routing profile in one click.

    Each profile fans out a small set of ``set_cog_routing`` ops
    (typically: disable at guild scope, then enable on detected
    matching channels). Stages via ``setup_draft.append`` with
    ``metadata.source="cog_routing_profile:<slug>"`` so the hub
    status badge attributes the choice back to the profile.
    """

    def __init__(self) -> None:
        from services.cog_routing_profiles import PROFILES

        options = [
            discord.SelectOption(
                label=profile.display_name[:100],
                value=profile.slug,
                description=profile.description[:100],
            )
            for profile in PROFILES.values()
        ]
        super().__init__(
            placeholder="Or use a ready-made choice…",
            min_values=1,
            max_values=1,
            options=options,
            custom_id="cog_routing_section_profile",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        from services.cog_routing_profiles import apply_profile, get_profile

        guild = interaction.guild
        if guild is None or interaction.guild_id is None:
            await interaction.response.send_message(
                "This can only be used in a server.",
                ephemeral=True,
            )
            return
        slug = self.values[0]
        profile = get_profile(slug)
        if profile is None:
            await interaction.response.send_message(
                "That choice no longer exists. Please pick another one.",
                ephemeral=True,
            )
            return
        try:
            ops = apply_profile(slug, guild)
        except Exception:
            logger.exception(
                "cog_routing: apply_profile failed (slug=%s)",
                slug,
            )
            await interaction.response.send_message(
                "That did not work. Please try again.",
                ephemeral=True,
            )
            return
        if not ops:
            await interaction.response.send_message(
                "That choice would change nothing here.",
                ephemeral=True,
            )
            return

        if not await can_stage(interaction, self.view):
            return
        staged = 0
        for op in ops:
            label = _label(
                str(op.value),
                op.target_kind or "guild",
                op.target_name or "",
                enabled=(op.metadata or {}).get("enabled") == "true",
            )
            try:
                await setup_draft.append(
                    op,
                    section_slug=SLUG,
                    staging_kind="manual",
                    guild_id=interaction.guild_id,
                    actor_id=interaction.user.id,
                    label=label,
                    metadata={
                        "source": f"cog_routing_profile:{slug}",
                        "confidence": "high",
                        "reason": f"Profile `{profile.display_name}`",
                        "risk": "medium",
                        "rollback_note": (
                            "Re-stage with a different profile or delete "
                            "the command_routing_policy rows manually."
                        ),
                    },
                )
                staged += 1
            except Exception:
                logger.exception(
                    "cog_routing: profile append failed (slug=%s, target=%s)",
                    slug,
                    op.target_id,
                )

        try:
            await setup_session.mark_in_progress(interaction.guild_id, step=SLUG)
            await setup_session.unmark_section_skipped(interaction.guild_id, SLUG)
        except Exception:
            logger.exception("cog_routing: mark_in_progress failed (profile)")

        try:
            pending = await setup_draft.count(interaction.guild_id)
        except Exception:
            logger.exception("cog_routing: setup_draft.count failed (profile)")
            pending = 0

        word = "change" if staged == 1 else "changes"
        await interaction.response.send_message(
            f"✅ **{profile.display_name}**: {staged} {word} ready. "
            f"Confirm in Check changes ({pending} waiting).",
            ephemeral=True,
        )


class CogRoutingSectionView(BaseView):
    """Entry view — hosts the scope picker plus a routing-profile batch picker."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        *,
        timeout: int = 300,
    ) -> None:
        super().__init__(author, public=False, timeout=timeout)
        self.add_item(_ScopeSelect())
        self.add_item(_RoutingProfileSelect())


# ---------------------------------------------------------------------------
# Draft staging
# ---------------------------------------------------------------------------


async def _stage_cog_routing(
    interaction: discord.Interaction,
    *,
    picker: discord.ui.View | None = None,
    scope_kind: str,
    scope_id: int | None,
    scope_name: str,
    cog_name: str,
    enabled: bool,
) -> None:
    if not await can_stage(interaction, picker):
        return
    guild = interaction.guild
    if guild is None:
        await interaction.response.send_message(
            "This can only be used in a server.",
            ephemeral=True,
        )
        return

    action_word = "enable" if enabled else "disable"
    op = SetupOperation(
        kind="set_cog_routing",
        subsystem="cog_routing",
        target_id=scope_id,
        target_name=scope_name,
        target_kind=scope_kind,
        value=cog_name,
        metadata={
            "source": "manual",
            "confidence": "high",
            "reason": (
                f"Operator chose to {action_word} `{cog_name}` for "
                f"{scope_kind} `{scope_name}`"
            ),
            "risk": "medium",
            "rollback_note": (
                f"Re-stage with the opposite flag, or delete the "
                f"command_routing_policy row for "
                f"({scope_kind}, {scope_id}, {cog_name})"
            ),
            "enabled": "true" if enabled else "false",
        },
    )
    label = _label(cog_name, scope_kind, scope_name, enabled=enabled)
    try:
        await setup_draft.append(
            op,
            section_slug=SLUG,
            staging_kind="manual",
            guild_id=guild.id,
            actor_id=interaction.user.id,
            label=label,
        )
    except Exception:
        logger.exception("cog_routing: setup_draft.append failed")
        await interaction.response.send_message(
            "That could not be saved. Please try again.",
            ephemeral=True,
        )
        return

    try:
        await setup_session.mark_in_progress(guild.id, step=SLUG)
        await setup_session.unmark_section_skipped(guild.id, SLUG)
    except Exception:
        logger.exception("cog_routing: mark_in_progress failed")

    if await finish_picker(interaction, picker):
        return

    try:
        pending = await setup_draft.count(guild.id)
    except Exception:
        logger.exception("cog_routing: setup_draft.count failed")
        pending = 0

    await interaction.response.send_message(
        f"✅ {label}. Confirm in Check changes ({pending} waiting).",
        ephemeral=True,
    )


# ---------------------------------------------------------------------------
# Section entry point
# ---------------------------------------------------------------------------


async def _customize_run(
    interaction: discord.Interaction,
    hub: SetupHubView | None,
) -> None:
    """Detailed routing picker — opened by the section card's Customize."""
    del hub
    guild = interaction.guild
    if guild is None:
        await interaction.response.send_message(
            "This can only be used in a server.",
            ephemeral=True,
        )
        return

    embed = build_cog_routing_embed()
    view = CogRoutingSectionView(interaction.user)
    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


async def run(interaction: discord.Interaction, hub: SetupHubView) -> None:
    """Cog routing section entry — shows the section card.

    No auto-recommended path: routing changes are server-wide and
    can silently break the bot's behaviour if misapplied. The card
    surfaces only the Customize and Skip buttons so the operator
    must explicitly engage the profile picker or the per-scope view.
    """
    from views.setup.section_card import show

    detected = (
        "Every feature works in every channel unless you turned it off. "
        "Press Customize to choose, for example games only in game channels."
    )
    await show(
        interaction,
        hub=hub,
        section=REGISTRY.get(SLUG),  # type: ignore[arg-type]
        detected_state=detected,
        on_customize=_customize_run,
        recommended_ops_builder=None,
    )


async def _build_detail_embed(
    guild: discord.Guild,
    *,
    session: object = None,
    draft_rows: object = None,
) -> discord.Embed:
    """Wizard-native detail embed for the cog-routing step."""
    del guild, session, draft_rows
    return build_cog_routing_embed()


def _build_detail_view(
    author: discord.Member | discord.User,
    *,
    section: SetupSection,
    guild: discord.Guild,
    session: object = None,
) -> CogRoutingSectionView:
    """Wizard-native detail view for the cog-routing step."""
    del section, guild, session
    return CogRoutingSectionView(author)


REGISTRY.register(
    SetupSection(
        slug=SLUG,
        about="Switch features off in chosen channels.",
        label="Features per channel",
        style=discord.ButtonStyle.secondary,
        run=run,
        emoji="🧭",
        order=70,
        op_kinds=frozenset({"set_cog_routing"}),
        description_if_skipped=(
            "Every feature keeps working in every channel. You can change this "
            "later with `!setup`."
        ),
        depths=frozenset({"advanced"}),
        customize=_customize_run,
        detail_embed_builder=_build_detail_embed,
        detail_view_builder=_build_detail_view,
    ),
)


__all__ = [
    "CogRoutingSectionView",
    "SLUG",
    "build_cog_routing_embed",
    "run",
]

"""Behavior chooser — the entry view of the Behavior UI (PR-C).

Server style and the place picker change tone only. Combined presets also change reply mode.

* Row 0: server style and combined presets.
* Row 1: ``Preview`` (reuses PR4B :class:`PreviewChannelSelectView`)
  and ``Advanced`` (opens the PR4A policy chooser for raw edits).

The chooser is a **page of the one AI anchor message** (AI nav plan
PR 2): each button ``edit_message``-es the anchor to the next page
(scope picker / preview / advanced) with a Back button, instead of
spawning a new ephemeral. The chooser carries no persistent state and
times out.
"""

from __future__ import annotations

import logging

import discord

logger = logging.getLogger("bot.views.ai.behavior.chooser")

_PANEL_COLOR = discord.Color.blurple()
_CHOOSER_TIMEOUT_SECONDS = 180


def build_behavior_chooser_page() -> tuple[discord.Embed, BehaviorChooserView]:
    """Return the chooser ``(embed, view)`` — the Back target for its pages."""
    return build_behavior_embed(), BehaviorChooserView()


def build_behavior_embed() -> discord.Embed:
    return discord.Embed(
        title="AI Behavior · Personality",
        description=(
            "Choose **Server style** or pick a channel or category below. "
            "Review the current style, choose Playful, Professional or Brief, "
            "or remove a style to follow the level above.\n\n"
            "**Combined presets** also change when I answer. Use these only if "
            "you want to change both the style and the reply rule.\n"
            "**Preview** checks your current access. **Advanced** opens reply permissions."
        ),
        color=_PANEL_COLOR,
    )


class BehaviorChooserView(discord.ui.View):
    """Ephemeral workflow dispatcher for the Behavior UI."""

    def __init__(self) -> None:
        super().__init__(timeout=_CHOOSER_TIMEOUT_SECONDS)
        from views.ai._nav import add_back_button, ai_home_page

        add_back_button(self, label="↩ AI home", builder=ai_home_page)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        # Canonical admin gate — honours the platform owner (config.BOT_OWNER_USER_ID).
        from views.base import interaction_is_admin

        if not interaction_is_admin(interaction):
            await interaction.response.send_message(
                "❌ Administrator permission required.",
                ephemeral=True,
            )
            return False
        return True

    @discord.ui.button(label="Server style", style=discord.ButtonStyle.success, row=0)
    async def server_style(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        from views.ai.behavior.style import open_style

        await open_style(interaction)

    @discord.ui.select(
        cls=discord.ui.ChannelSelect,
        channel_types=[discord.ChannelType.text, discord.ChannelType.category],
        placeholder="Style for a channel or category…",
        row=3,
    )
    async def place_style(
        self, interaction: discord.Interaction, select: discord.ui.ChannelSelect
    ) -> None:
        from views.ai.behavior.style import open_style

        await open_style(interaction, select.values[0])

    @discord.ui.button(
        label="Channel preset",
        style=discord.ButtonStyle.primary,
        row=0,
    )
    async def channel_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        from views.ai.behavior.scope_picker import BehaviorChannelSelectView

        view = BehaviorChannelSelectView()
        _add_back_to_behavior(view)
        await interaction.response.edit_message(
            embed=_behavior_page_embed(
                "Behavior · channel",
                "Pick a channel — the next step lists the available presets.",
            ),
            view=view,
        )

    @discord.ui.button(
        label="Category preset",
        style=discord.ButtonStyle.primary,
        row=0,
    )
    async def category_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        from views.ai.behavior.scope_picker import BehaviorCategorySelectView

        view = BehaviorCategorySelectView()
        _add_back_to_behavior(view)
        await interaction.response.edit_message(
            embed=_behavior_page_embed(
                "Behavior · category",
                "Pick a category — the next step lists the available presets.",
            ),
            view=view,
        )

    @discord.ui.button(
        label="Preview access",
        style=discord.ButtonStyle.secondary,
        row=1,
    )
    async def preview_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        # Reuse PR4B's preview view — never re-implement the dry-run
        # path.
        from views.ai.policy.preview_view import PreviewChannelSelectView

        view = PreviewChannelSelectView()
        _add_back_to_behavior(view)
        await interaction.response.edit_message(
            embed=_behavior_page_embed(
                "Behavior · preview (dry-run)",
                "Pick a channel to preview the effective AI policy as your user.",
            ),
            view=view,
        )

    @discord.ui.button(
        label="Routing matrix",
        style=discord.ButtonStyle.secondary,
        row=1,
    )
    async def matrix_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        # PR-G: read-only routing matrix. Operator picks a channel,
        # the resolver runs in dry-run mode.
        from views.ai.routing import RoutingMatrixSelectView

        view = RoutingMatrixSelectView()
        _add_back_to_behavior(view)
        await interaction.response.edit_message(
            embed=_behavior_page_embed(
                "Behavior · routing matrix",
                "Pick a channel to dry-run the AI routing matrix.",
            ),
            view=view,
        )

    @discord.ui.button(
        label="Advanced",
        style=discord.ButtonStyle.secondary,
        row=2,
    )
    async def advanced_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        # Punt to the existing raw policy chooser (PR4A); the sentinel
        # PR-C-pre landed means partial edits there are now safe. Swap
        # the anchor to the policy chooser page in place.
        from views.ai.policy.chooser import build_policy_chooser_page

        embed, view = build_policy_chooser_page()
        await interaction.response.edit_message(embed=embed, view=view)


def _behavior_page_embed(title: str, instruction: str) -> discord.Embed:
    """A focused page embed for a Behavior sub-page rendered on the anchor."""
    return discord.Embed(
        title=title,
        description=instruction,
        color=_PANEL_COLOR,
    ).set_footer(text="Administrator-only · in-place navigation.")


def _add_back_to_behavior(view: discord.ui.View) -> None:
    """Attach a Back button that returns the anchor to the Behavior chooser."""
    from views.ai._nav import add_back_button

    add_back_button(view, label="↩ AI Behavior", builder=build_behavior_chooser_page)


__all__ = [
    "BehaviorChooserView",
    "build_behavior_chooser_page",
    "build_behavior_embed",
]

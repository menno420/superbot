"""LoggingPanelView — S7d admin panel for server-logging customization.

Interactive hub for the logging subsystem.  Buttons open the
existing S7b / S7c flows as ephemeral followups:

* 📝 **Refresh Status** — re-renders the status embed in place.
* ⚙️ **Change settings** — the logging settings page, with the on/off switch.
* 🔗 **Set Mod Channel** — opens :class:`LogChannelSelectView` for
  ``logging.mod_channel`` (ephemeral followup; routes through
  :class:`BindingMutationPipeline`).
* 🔗 **Set Cleanup Channel** — same for ``logging.cleanup_channel``.
* 🆕 **Create Mod Channel** — opens preview + Confirm via
  :class:`LogChannelProvisionView` (ephemeral followup; routes
  through :class:`ResourceProvisioningPipeline`).
* 🆕 **Create Cleanup Channel** — same for cleanup.
* 🔔 **Test** — fires a synthetic warn event via
  :func:`services.server_logging.log_event` (same as
  ``!logging test``).
* ↩ **Overview** — re-renders the status embed (same as Refresh).

The panel is intentionally a thin entry point: every action goes
through an existing audited pipeline.  No mutation happens in this
file; nothing here writes scalar settings, bindings, or resources
directly.
"""

from __future__ import annotations

import logging

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit
from views.base import HubView
from views.settings.open_settings import OpenSettingsPageButton

logger = logging.getLogger("bot.cogs.logging.panel")


async def build_panel_embed(guild: discord.Guild | None) -> discord.Embed:
    """Reuse :func:`build_logging_status_embed` as the panel landing embed.

    The panel always opens to the status view so the operator sees
    the current configuration without an extra click.
    """
    from cogs.logging_cog import build_logging_status_embed

    return await build_logging_status_embed(guild)


async def render_test_result(guild: discord.Guild, *, sent: bool) -> str:
    """What the test did, and what to do when nothing arrived."""
    from services import server_logging

    if sent:
        return "✅ I posted a test message in your log channel."
    if not await server_logging.is_enabled(guild.id):
        return (
            "Nothing was sent: logging is off. Press **⚙️ Change settings** in "
            "`!logging` to turn it on."
        )
    channel = await server_logging.resolve_log_channel(guild, "mod")
    if channel is None:
        return (
            "Nothing was sent: I have no moderation log channel I can use. "
            "Press **Set Mod Channel** in `!logging` to pick one."
        )
    return (
        f"Nothing was sent: I could not post in {channel.mention}. Check that I may "
        "see it, send messages and embed links there, and that only staff can read it."
    )


class LoggingPanelView(HubView):
    """Logging admin hub — Status + Set + Create + Test."""

    SUBSYSTEM = "logging"

    def __init__(self, author: discord.Member | discord.User) -> None:
        super().__init__(author)
        self.add_item(OpenSettingsPageButton("logging", row=0))

    @discord.ui.button(
        label="📝 Refresh Status",
        style=discord.ButtonStyle.blurple,
        row=0,
        custom_id="logging_panel.status",
    )
    async def status_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not await safe_defer(interaction):
            return
        embed = await build_panel_embed(interaction.guild)
        await safe_edit(interaction, embed=embed, view=self)

    @discord.ui.button(
        label="🔗 Set Mod Channel",
        style=discord.ButtonStyle.blurple,
        row=1,
        custom_id="logging_panel.set_mod",
    )
    async def set_mod_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        await _open_select(interaction, kind="mod")

    @discord.ui.button(
        label="🔗 Set Cleanup Channel",
        style=discord.ButtonStyle.blurple,
        row=1,
        custom_id="logging_panel.set_cleanup",
    )
    async def set_cleanup_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        await _open_select(interaction, kind="cleanup")

    @discord.ui.button(
        label="🆕 Create Mod Channel",
        style=discord.ButtonStyle.success,
        row=2,
        custom_id="logging_panel.create_mod",
    )
    async def create_mod_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        await _open_provision(interaction, kind="mod")

    @discord.ui.button(
        label="🆕 Create Cleanup Channel",
        style=discord.ButtonStyle.success,
        row=2,
        custom_id="logging_panel.create_cleanup",
    )
    async def create_cleanup_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        await _open_provision(interaction, kind="cleanup")

    @discord.ui.button(
        label="🔔 Test",
        style=discord.ButtonStyle.secondary,
        row=3,
        custom_id="logging_panel.test",
    )
    async def fire_test_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                "This only works in a server.",
                ephemeral=True,
            )
            return
        if not await safe_defer(interaction, ephemeral=True):
            return
        from services import server_logging

        sent = await server_logging.log_event(
            interaction.guild,
            action="warn",
            target_id=interaction.user.id,
            actor_id=interaction.user.id,
            reason="Test from the logging menu",
        )
        await interaction.followup.send(
            await render_test_result(interaction.guild, sent=sent),
            ephemeral=True,
        )

    @discord.ui.button(
        label="🗺️ Routes",
        style=discord.ButtonStyle.blurple,
        row=3,
        custom_id="logging_panel.routes",
    )
    async def routes_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        """Open the Phase 9b Routes subpage for severity/audit channels."""
        # Local import — routes_panel pulls in server_logging's route
        # tables and the resolver, which we don't need at panel-load
        # time.
        from cogs.logging.routes_panel import (
            LoggingRoutesView,
            build_routes_embed,
            offered_kinds,
        )
        from views.navigation import carry_back

        if not await safe_defer(interaction):
            return
        view = LoggingRoutesView(
            interaction.user,
            await offered_kinds(interaction.guild),
        )
        # Carry any externally-attached back (↩ Back to Settings / Help, added
        # by the opener) onto the fresh Routes view so it survives the round
        # trip — without this the panel loses its parent-nav going into Routes.
        carry_back(self, view)
        embed = await build_routes_embed(interaction.guild)
        await safe_edit(interaction, embed=embed, view=view)

    @discord.ui.button(
        label="↩ Overview",
        style=discord.ButtonStyle.secondary,
        row=4,
        custom_id="logging_panel.overview",
    )
    async def overview_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not await safe_defer(interaction):
            return
        embed = await build_panel_embed(interaction.guild)
        await safe_edit(interaction, embed=embed, view=self)


# ---------------------------------------------------------------------------
# Sub-action openers — each opens an ephemeral followup
# ---------------------------------------------------------------------------


async def _open_select(interaction: discord.Interaction, *, kind: str) -> None:
    """Open the existing :class:`LogChannelSelectView` as an ephemeral followup."""
    if interaction.guild is None:
        await interaction.response.send_message(
            "This only works in a server.",
            ephemeral=True,
        )
        return
    from cogs.logging.select_view import LogChannelSelectView, _label_for

    view = LogChannelSelectView(interaction.user, kind)
    await interaction.response.send_message(
        f"Pick the channel for the **{_label_for(kind)}**. Only staff should be able "
        "to read it.",
        view=view,
        ephemeral=True,
    )


async def _open_provision(interaction: discord.Interaction, *, kind: str) -> None:
    """Open the existing :class:`LogChannelProvisionView` (with preview)."""
    if interaction.guild is None:
        await interaction.response.send_message(
            "This only works in a server.",
            ephemeral=True,
        )
        return
    from cogs.logging.provision_view import (
        LogChannelProvisionView,
        build_preview_embed,
    )
    from services.server_logging import UNUSED_ROUTES

    if kind in UNUSED_ROUTES:
        await interaction.response.send_message(
            "I do not send anything to this log yet, so I will not make a channel "
            "that stays empty.",
            ephemeral=True,
        )
        return

    embed, allowed = await build_preview_embed(interaction.guild, kind)
    view = LogChannelProvisionView(interaction.user, kind, confirm_enabled=allowed)
    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


__all__ = ["LoggingPanelView", "build_panel_embed"]

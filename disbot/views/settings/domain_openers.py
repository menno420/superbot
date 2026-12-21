"""Openers for the Settings hub's domain-config panels.

A :class:`~core.runtime.subsystem_schema.DomainPanelSpec` may name one of
these with ``opener="views.settings.domain_openers:<function>"``. The
Settings subsystem page renders a button per declared panel and calls the
opener on click, so an admin reaches the panel that actually holds the
configuration from ``!settings`` instead of having to know its command.

Every opener takes the clicking :class:`discord.Interaction` and returns
``(embed, view)``. Openers only *build* the destination panel; each
panel's own callbacks re-check authority on every click, as they do when
opened from their command.
"""

from __future__ import annotations

import discord

from core.runtime.interaction_helpers import help_ctx_shim


def _server_only(what: str) -> tuple[discord.Embed, discord.ui.View]:
    return (
        discord.Embed(description=f"{what} can only be configured inside a server."),
        discord.ui.View(),
    )


async def open_help_editor(
    interaction: discord.Interaction,
) -> tuple[discord.Embed, discord.ui.View]:
    """The Help appearance editor (same panel as Server Management → ✏️ Help editor)."""
    from views.help.editor import HelpEditorHomeView, build_editor_home_embed

    if interaction.guild is None:
        return _server_only("Help appearance")
    embed = await build_editor_home_embed(interaction.guild.id)
    return embed, HelpEditorHomeView(interaction.user, interaction.guild.id)


async def open_ticket_config(
    interaction: discord.Interaction,
) -> tuple[discord.Embed, discord.ui.View]:
    """The help-desk setup panel (same panel as ``!ticketsetup``)."""
    from views.tickets.config_panel import open_ticket_config_panel

    if interaction.guild is None:
        return _server_only("The help desk")
    return await open_ticket_config_panel(interaction.user, guild=interaction.guild)


async def open_starboard_config(
    interaction: discord.Interaction,
) -> tuple[discord.Embed, discord.ui.View]:
    """The starboard config panel (same panel as ``!starboard panel``)."""
    from views.starboard import StarboardConfigPanel

    if interaction.guild is None:
        return _server_only("The starboard")
    panel = StarboardConfigPanel(help_ctx_shim(interaction))  # type: ignore[arg-type]
    return await panel.build_embed(), panel


async def open_prohibited_words(
    interaction: discord.Interaction,
) -> tuple[discord.Embed, discord.ui.View]:
    """The prohibited-words panel (same panel as ``!wordmenu``).

    Re-test 2026-12-21: words sat two clicks deeper, under Cleanup policies.
    Reached through the cog's ``build_word_menu`` (no views → cogs import).
    """
    if interaction.guild is None:
        return _server_only("Prohibited words")
    cog = interaction.client.get_cog("Cleanup")  # type: ignore[attr-defined]
    builder = getattr(cog, "build_word_menu", None)
    if builder is None:
        return (
            discord.Embed(description="Prohibited words are unavailable right now."),
            discord.ui.View(),
        )
    return await builder(interaction)


async def open_xp_config(
    interaction: discord.Interaction,
) -> tuple[discord.Embed, discord.ui.View]:
    """The XP configuration panel (same panel as ``!xpconfig``)."""
    from views.xp.config_panel import XpConfigView

    if interaction.guild is None:
        return _server_only("XP")
    view = XpConfigView(help_ctx_shim(interaction))  # type: ignore[arg-type]
    return await view.build_embed(), view


__all__ = [
    "open_help_editor",
    "open_starboard_config",
    "open_ticket_config",
    "open_xp_config",
]

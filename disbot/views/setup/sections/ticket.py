"""Support tickets. The wizard prepares changes, standalone ticket setup saves directly."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord

from services import setup_session
from services.setup_sections import REGISTRY, SetupSection
from views.tickets import open_ticket_config_panel

if TYPE_CHECKING:
    from views.setup.hub import SetupHubView

logger = logging.getLogger("bot.views.setup.sections.ticket")

SLUG = "ticket"


async def _open_panel(
    interaction: discord.Interaction,
    hub: SetupHubView | None,
) -> None:
    """Open the shared ticket config panel (hub button + wizard Customize)."""
    del hub
    guild = interaction.guild
    if guild is None:
        await interaction.response.send_message(
            "This can only be used in a server.",
            ephemeral=True,
        )
        return
    embed, view = await open_ticket_config_panel(
        interaction.user, guild=guild, wizard=True
    )
    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
    try:
        await setup_session.mark_in_progress(guild.id, step=SLUG)
    except Exception:  # pragma: no cover — progress marker is best-effort
        logger.exception("ticket section: mark_in_progress failed")


async def run(interaction: discord.Interaction, hub: SetupHubView) -> None:
    """Section entry — open the ticket config panel."""
    await _open_panel(interaction, hub)


REGISTRY.register(
    SetupSection(
        slug=SLUG,
        about="Private help requests between a member and staff.",
        label="Support Tickets",
        style=discord.ButtonStyle.secondary,
        run=run,
        emoji="🎫",
        order=72,
        op_kinds=frozenset(),
        description_if_skipped="Ticket access and transcript settings stay as they are.",
        depths=frozenset({"standard", "advanced"}),
        customize=_open_panel,
    ),
)


__all__ = ["SLUG", "run"]

"""Final-review section — loads the per-guild draft and hands it
to :class:`views.setup.final_review.FinalReviewView` for apply.

The section is the sole apply gate for the wizard's draft-first
flow.  It reads :mod:`services.setup_draft` for the staged
rows and constructs the view; the view applies them in canonical phase
order on click and removes each one that succeeded.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord

from core.runtime.interaction_helpers import safe_defer, safe_followup
from services.setup_sections import REGISTRY, SetupSection

if TYPE_CHECKING:
    from views.setup.hub import SetupHubView

logger = logging.getLogger("bot.views.setup.sections.final_review")

SLUG = "final_review"


async def run(interaction: discord.Interaction, hub: SetupHubView) -> None:
    del hub
    from views.setup.final_review import load_final_review

    if interaction.guild is None:
        await interaction.response.send_message(
            "This can only be used in a server.", ephemeral=True
        )
        return
    if not await safe_defer(interaction, ephemeral=True, thinking=True):
        return
    embed, final = await load_final_review(interaction.user, interaction.guild)
    await safe_followup(interaction, embed=embed, view=final, ephemeral=True)


REGISTRY.register(
    SetupSection(
        slug=SLUG,
        about="See every change, then apply.",
        label="Check changes",
        style=discord.ButtonStyle.secondary,
        run=run,
        order=90,
    ),
)


__all__ = ["SLUG", "run"]

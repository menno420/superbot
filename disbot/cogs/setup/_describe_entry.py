"""Entry points for ``/setup-describe`` and ``!setupdescribe`` — the
natural-language setup wedge.

The prefix redirects to the private slash flow. When an outside AI is set up and this
server has the AI on, the person first sees exactly what would be sent
(:class:`views.setup.ai_review.preview.AskAIPreviewView`). Otherwise the built-in name
rules suggest, and nothing leaves the bot. Both end in the
:class:`views.setup.ai_review.main_panel.AIReviewPanelView`, so the operator reviews →
accepts → applies through the audited Final Review path. Nothing is created or changed
here; this surface only *proposes*.

Extracted from :mod:`cogs.setup_cog` to keep the cog file under the 800-LOC
ceiling, matching the sibling :mod:`cogs.setup._wizard_entry`.
"""

from __future__ import annotations

import logging

import discord
from discord.ext import commands

logger = logging.getLogger("bot.cogs.setup.describe_entry")

# Keep the free-form description bounded so an accidental paste can't bloat the
# prompt payload; the wedge only needs a sentence or two of intent.
_MAX_DESCRIPTION = 600

_EMPTY_HINT = (
    "Describe your server in a sentence or two and I'll suggest a setup, for "
    "example: `a small gaming community; people say hello in #welcome`."
)


def _clean_description(raw: str) -> str:
    return (raw or "").strip()[:_MAX_DESCRIPTION]


async def open_describe_from_slash(
    interaction: discord.Interaction,
    description: str,
) -> None:
    """Slash entry point. Ephemeral throughout."""
    guild = interaction.guild
    member = interaction.user
    if guild is None or not isinstance(member, discord.Member):
        await interaction.response.send_message(
            "Use `/setup-describe` from inside the server.",
            ephemeral=True,
        )
        return

    text = _clean_description(description)
    if not text:
        await interaction.response.send_message(_EMPTY_HINT, ephemeral=True)
        return

    from core.runtime.interaction_helpers import safe_defer
    from services import guild_snapshot
    from services.setup_natural_language_advisor import can_ask
    from services.setup_plan import DeterministicAdvisor
    from views.base import BaseView
    from views.setup.ai_review.main_panel import (
        AIReviewPanelView,
        build_ai_review_embed,
    )
    from views.setup.ai_review.preview import NAMES_ONLY, AskAIPreviewView

    if not await safe_defer(interaction, ephemeral=True, thinking=True):
        return
    view: BaseView
    try:
        snapshot = await guild_snapshot.collect(guild)
        if await can_ask(guild.id):
            view = AskAIPreviewView(member, snapshot=snapshot, typed=text)
            embed, note = view.render(), ""
        else:
            draft = await DeterministicAdvisor().suggest(snapshot)
            view = AIReviewPanelView(member, draft=draft, snapshot=snapshot)
            embed, note = build_ai_review_embed(draft), NAMES_ONLY
    except Exception:
        logger.exception("setup-describe: no plan")
        await interaction.followup.send(
            "I couldn't read this server to make a plan. Nothing was sent or changed.",
            ephemeral=True,
        )
        return
    view.message = await interaction.followup.send(
        content=note,
        embed=embed,
        view=view,
        ephemeral=True,
        wait=True,
    )


async def open_describe_from_prefix(
    ctx: commands.Context,
    description: str,
) -> None:
    """Keep proposals and guild configuration out of public prefix replies."""
    del description
    await ctx.send(
        "Use `/setup-describe` to review a plan privately. "
        "Your original message is visible to anyone who can read this channel."
    )


__all__ = ["open_describe_from_prefix", "open_describe_from_slash"]

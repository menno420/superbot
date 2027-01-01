"""Replace a deferred private review, with one private delivery fallback."""

from __future__ import annotations

import asyncio
import logging

import discord
from aiohttp import ClientError

from core.runtime.interaction_helpers import safe_followup
from views.base import BaseView

log = logging.getLogger("bot")


async def show(
    interaction: discord.Interaction, content: str, view: BaseView | None = None
) -> None:
    mentions = discord.AllowedMentions.none()
    try:
        await interaction.edit_original_response(
            content=content, view=view, allowed_mentions=mentions
        )
    except (discord.HTTPException, ClientError, OSError, asyncio.TimeoutError):
        try:
            await safe_followup(
                interaction,
                content,
                ephemeral=True,
                view=view,
                allowed_mentions=mentions,
            )
        except (discord.HTTPException, ClientError, OSError, asyncio.TimeoutError):
            log.warning("Private role review response unavailable", exc_info=True)

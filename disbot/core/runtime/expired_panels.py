"""Answer a press on buttons nothing listens to any more.

A panel stops listening after a few minutes, and after a restart. A public one
then greys out its buttons, but a private one stays on screen looking usable,
and pressing it gave Discord's red "interaction failed". Every press reaches the
interaction router, so the ones no view handles get an answer here instead.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import discord

from core.runtime.interaction_helpers import safe_defer

logger = logging.getLogger("bot.runtime.expired_panels")

EXPIRED = "⌛ These buttons have expired. Please open this again."

# Room for a view that closed itself while still working on its answer.
_GRACE_SECONDS = 1.5


def _listening(interaction: discord.Interaction, custom_id: str) -> bool:
    """Whether some view takes this press; ``True`` when that cannot be told."""
    store = getattr(
        getattr(interaction.client, "_connection", None), "_view_store", None
    )
    views = getattr(store, "_views", None)
    if not isinstance(views, dict):
        return True
    data: Any = interaction.data or {}
    key = (data.get("component_type"), custom_id)
    message_id = interaction.message.id if interaction.message else None
    if key in views.get(message_id, {}) or key in views.get(None, {}):
        return True
    patterns = getattr(store, "_dynamic_items", None) or {}
    return any(pattern.fullmatch(custom_id) for pattern in patterns)


def _has_live_view(interaction: discord.Interaction) -> bool:
    views = interaction.client._connection._view_store._views
    return bool(interaction.message and views.get(interaction.message.id))


async def answer_if_expired(interaction: discord.Interaction, custom_id: str) -> bool:
    """Say so when the pressed button has expired; return whether it had."""
    if interaction.type is discord.InteractionType.modal_submit:
        if not custom_id.startswith("finder:search:"):
            return False
        # A stopped or pre-restart form has no listener. Never inspect or replay its fields.
        store = getattr(
            getattr(interaction.client, "_connection", None), "_view_store", None
        )
        modals = getattr(store, "_modals", None)
        if (
            not isinstance(modals, dict)
            or custom_id in modals
            or interaction.response.is_done()
        ):
            return False
        try:
            await interaction.response.send_message(
                "⌛ Search expired. Open `/help` → **Find something** and enter your question again.",
                ephemeral=True,
            )
        except (discord.HTTPException, discord.InteractionResponded):
            logger.debug("expired_panels: could not answer search", exc_info=True)
        return True
    if interaction.type is not discord.InteractionType.component:
        return False
    if _listening(interaction, custom_id):
        return False
    await asyncio.sleep(_GRACE_SECONDS)
    if interaction.response.is_done():
        return False
    try:
        if _has_live_view(interaction):
            # The page moved on between the press and now; its new buttons work.
            await safe_defer(interaction)
            return False
        notice = EXPIRED
        if custom_id.startswith("finder:") or custom_id in {
            "help_categories:find",
            "personal:find",
            "settings_hub.find",
        }:
            notice = "⌛ Search expired. Open `/help` and choose **Find something**."
        flags = getattr(interaction.message, "flags", None)
        if flags is not None and flags.ephemeral and not flags.components_v2:
            await interaction.response.edit_message(view=None)
            await interaction.followup.send(notice, ephemeral=True)
        else:
            await interaction.response.send_message(notice, ephemeral=True)
    except (discord.HTTPException, discord.InteractionResponded):
        logger.debug("expired_panels: could not answer", exc_info=True)
    return True


__all__ = ["EXPIRED", "answer_if_expired"]

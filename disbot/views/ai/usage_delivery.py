"""Private chart delivery, including replacement and the accessible text fallback."""

from __future__ import annotations

import asyncio
import io
import logging
from collections.abc import Callable
from contextlib import closing

import discord

from utils.usage_card import Card, render_usage

log = logging.getLogger(__name__)
# Bound the memory used by 2x canvases, including simultaneous member checks.
_slots = asyncio.Semaphore(2)


async def render_chart(chart: Callable[[], Card]) -> bytes | None:
    """Share the off-thread render limit with the scheduled owner dashboard."""
    if _slots.locked():
        return None
    async with _slots:
        return await asyncio.to_thread(render_usage, chart())


async def deliver(
    interaction: discord.Interaction,
    *,
    chart: Callable[[], Card] | None,
    caption: str,
    embed: discord.Embed | None = None,
    text: str | None = None,
    view: discord.ui.View | None = None,
) -> None:
    """Only edit the deferred private response. Never post a channel fallback."""
    if chart is not None:
        try:
            png = await render_chart(chart)
            if png:
                description = text or ""
                if embed:
                    description = "\n".join(
                        [
                            embed.title or "",
                            embed.description or "",
                            *(f"{field.name} {field.value}" for field in embed.fields),
                        ]
                    )
                with closing(
                    discord.File(
                        io.BytesIO(png),
                        filename="superbot-usage.png",
                        description=description.replace("**", "").replace("`", "")[
                            :1024
                        ],
                    )
                ) as file:
                    await interaction.edit_original_response(
                        content=caption, embed=None, attachments=[file], view=view
                    )
                return
        except discord.NotFound:
            raise
        except Exception as exc:
            log.warning("Usage card failed, using text (%s)", type(exc).__name__)
    await interaction.edit_original_response(
        content=text, embed=embed, attachments=[], view=view
    )

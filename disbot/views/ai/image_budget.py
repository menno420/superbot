"""The platform owner's page: what images use of the budget, today and this month."""

from __future__ import annotations

import logging

import discord

from config import is_platform_owner
from core.runtime.interaction_helpers import safe_defer
from services import ai_gateway

logger = logging.getLogger("bot.views.ai.image_budget")


def build_image_budget_embed(report: ai_gateway.ImageUsageReport) -> discord.Embed:
    budget = report.budget
    embed = discord.Embed(
        title="Image budget",
        description=(
            "The whole bot, all servers together. Amounts are Cloudflare neurons "
            "the bot reserved; Cloudflare's own page has the real bill.\n"
            "A quick image is about 58, a quality image about 104."
        ),
        color=discord.Color.blurple(),
    )
    embed.add_field(
        name="Today",
        value=f"{report.today:,} of {budget.daily:,} · {report.today_images} images",
        inline=False,
    )
    embed.add_field(
        name="Asked by members",
        value=f"{report.today_manual:,} of {budget.manual:,}",
    )
    embed.add_field(
        name="Adventure pictures",
        value=f"{report.today_adventure:,} of {budget.adventure:,}",
    )
    embed.add_field(
        name="This month",
        value=f"{report.month:,} of {budget.monthly:,} · {report.month_images} images",
        inline=False,
    )
    embed.add_field(
        name="Limits",
        value=(
            f"One server: {budget.server_share('manual'):,} a day "
            f"({budget.server_percent}% of what members share)\n"
            f"One member: {budget.member_images} images a day"
        ),
        inline=False,
    )
    if budget.refused:
        embed.add_field(
            name="⚠️ Settings not used",
            value=(
                "These are not a number the bot accepts, so the normal value counts: "
                + ", ".join(f"`{name}`" for name in budget.refused)
            ),
            inline=False,
        )
    embed.set_footer(text="Days and months start at midnight UTC.")
    return embed


async def open_image_budget(interaction: discord.Interaction) -> None:
    """Only for the platform owner: the numbers are about every server."""
    if not is_platform_owner(interaction.user.id):
        await interaction.response.send_message(
            "Only the owner of the bot can see the image budget.",
            ephemeral=True,
        )
        return
    if not await safe_defer(interaction, ephemeral=True, thinking=True):
        return
    try:
        report = await ai_gateway.image_usage_report()
    except Exception as exc:
        logger.warning("image budget page failed: %s", type(exc).__name__)
        await interaction.edit_original_response(
            content="I can't read the image budget right now. Please try again.",
        )
        return
    await interaction.edit_original_response(embed=build_image_budget_embed(report))

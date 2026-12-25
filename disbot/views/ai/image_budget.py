"""The platform owner's page: what images use of the budget, today and this month."""

from __future__ import annotations

import logging

import discord

from config import is_platform_owner
from core.runtime.interaction_helpers import safe_defer
from services import ai_gateway
from views.ai.usage_charts import budget_card
from views.ai.usage_delivery import deliver
from views.ai.usage_report import budget_meter

logger = logging.getLogger("bot.views.ai.image_budget")


def build_image_budget_embed(report: ai_gateway.ImageUsageReport) -> discord.Embed:
    budget = report.budget
    embed = discord.Embed(
        title="🖼️ Image budget",
        description=(
            "**All servers** · Cloudflare neurons reserved\n"
            "Quick ≈ 58 neurons  ·  Quality ≈ 104 neurons"
        ),
        color=discord.Color.blurple(),
    )

    def add(name: str, used: int, limit: int, images: int | None = None) -> None:
        count = (
            ""
            if images is None
            else f" · {images:,} {'request' if images == 1 else 'requests'}"
        )
        embed.add_field(
            name=name,
            value=f"{budget_meter(used, limit)}\n{used:,} of {limit:,}{count}",
            inline=images is None,
        )

    add("Today", report.today, budget.daily, report.today_images)
    add("Member requests today", report.today_manual, budget.manual)
    add("Adventure today", report.today_adventure, budget.adventure)
    add("This month", report.month, budget.monthly, report.month_images)
    embed.add_field(
        name="Daily limits",
        value=(
            f"Per server · **{budget.server_share('manual'):,}** neurons for members and "
            f"**{budget.server_share('adventure'):,}** for adventures "
            f"({budget.server_percent}% of each budget)\n"
            f"Per member · **{budget.member_images}** requests across all servers"
        ),
        inline=False,
    )
    if budget.refused:
        embed.add_field(
            name="⚠️ Settings not used",
            value=(
                "Using defaults for invalid settings · "
                + ", ".join(f"`{name}`" for name in budget.refused)
            ),
            inline=False,
        )
    embed.set_footer(
        text="Resets at 00:00 UTC daily and on the first of each month. Reservations are estimates."
    )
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
    embed = build_image_budget_embed(report)
    limits = report.budget
    caption = (
        f"**{report.today_images:,} requests today** · {report.month_images:,} this month\n"
        f"Member requests · {report.today_manual:,} / {limits.manual:,} neurons   "
        f"Adventure · {report.today_adventure:,} / {limits.adventure:,}\n"
        f"Monthly · {report.month:,} / {limits.monthly:,} neurons   "
        f"Daily · {limits.member_images} attempts per member\n"
        f"One server, daily · {limits.server_share('manual'):,} for members and "
        f"{limits.server_share('adventure'):,} for adventures. After that a scene has no new picture\n"
        "Quick ≈ 58 · Quality ≈ 104 neurons. Resets at midnight UTC."
    )
    if limits.refused:
        caption += "\n⚠️ " + str(embed.fields[-1].value)
    await deliver(
        interaction, chart=lambda: budget_card(report), caption=caption, embed=embed
    )

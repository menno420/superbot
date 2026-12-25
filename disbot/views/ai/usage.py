"""Private, read-only AI panel pages. Every entry and callback rechecks ownership."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import discord

import config
from core.runtime import usage as meter
from core.runtime.component_registry import progress_bar
from core.runtime.interaction_helpers import safe_defer
from services import usage_service
from views.ai.image_budget import open_image_budget
from views.ai.usage_charts import member_card, report_card
from views.ai.usage_delivery import deliver
from views.ai.usage_report import (
    SECTIONS,
    build_usage_embed,
    chart_caption,
    selection_label,
)


async def _owner(interaction: discord.Interaction) -> bool:
    if config.is_platform_owner(interaction.user.id):
        return True
    if not interaction.response.is_done():
        await interaction.response.send_message(
            "Only the bot owner can see these statistics.", ephemeral=True
        )
    return False


class UsageView(discord.ui.View):
    def __init__(
        self,
        days: int = 1,
        local: bool = False,
        detail: str = "Overview",
        *,
        graphical: bool = True,
    ) -> None:
        super().__init__(timeout=300)
        self.days, self.local, self.detail = days, local, detail
        self.graphical = graphical
        if not graphical:
            self.mode.label = "Show chart"
        active = {1: self.today, 7: self.week, 30: self.month}[days]
        active.style = discord.ButtonStyle.primary
        if local:
            self.here.label = "All servers"
        for name, (icon, hint) in SECTIONS.items():
            self.section.add_option(
                label=name, emoji=icon, description=hint, default=detail == name
            )

    def set_filters(self, report: usage_service.Report) -> None:
        # Keep a selected filter visible even outside the new scope's top results.
        keys = [f"Provider · {name}" for name, _ in report.providers.most_common(6)]
        keys += [f"Feature · {name}" for name, _ in report.features.most_common(12)]
        if self.detail not in SECTIONS and self.detail not in keys:
            keys.append(self.detail)
        for key in keys:
            self.section.add_option(
                label=selection_label(key)[:100],
                value=key,
                default=self.detail == key,
            )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await _owner(interaction)

    async def refresh(
        self,
        interaction: discord.Interaction,
        *,
        days: int | None = None,
        toggle: bool = False,
        detail: str | None = None,
        switch_mode: bool = False,
    ) -> None:
        feature = (
            "usage.period"
            if days
            else "usage.scope"
            if toggle
            else "usage.mode"
            if switch_mode
            else "usage.section"
            if detail
            else "usage.refresh"
        )
        with meter.direct(interaction, feature) as observed:
            if not await _owner(interaction):
                observed.outcome = "denied"
                return
            local = self.local != toggle
            if local and interaction.guild_id is None:
                await interaction.response.send_message(
                    "Open this page in a server to filter it.", ephemeral=True
                )
                observed.outcome = "denied"
                return
            if not await safe_defer(interaction):
                observed.outcome = "error"
                return
            await _show(
                interaction,
                days or self.days,
                local,
                detail or self.detail,
                graphical=self.graphical != switch_mode,
            )

    @discord.ui.button(label="Today", row=0)
    async def today(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await self.refresh(interaction, days=1)

    @discord.ui.button(label="7 days", row=0)
    async def week(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await self.refresh(interaction, days=7)

    @discord.ui.button(label="30 days", row=0)
    async def month(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await self.refresh(interaction, days=30)

    @discord.ui.button(label="Text report", row=0)
    async def mode(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await self.refresh(interaction, switch_mode=True)

    @discord.ui.button(label="Refresh", emoji="🔄", row=1)
    async def reload_data(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await self.refresh(interaction)

    @discord.ui.button(label="This server", row=1)
    async def here(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await self.refresh(interaction, toggle=True)

    @discord.ui.button(label="Image budget", row=1)
    async def budget(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        with meter.direct(interaction, "usage.budget") as observed:
            if await _owner(interaction):
                await open_image_budget(interaction)
            else:
                observed.outcome = "denied"

    @discord.ui.select(placeholder="Choose a breakdown", row=2)
    async def section(
        self, interaction: discord.Interaction, select: discord.ui.Select
    ) -> None:
        await self.refresh(interaction, detail=select.values[0])


async def _show(
    interaction: discord.Interaction,
    days: int,
    local: bool,
    detail: str,
    *,
    graphical: bool = True,
) -> None:
    report = await usage_service.overview(
        interaction.user.id, days, interaction.guild_id if local else None
    )
    view = UsageView(days, local, detail, graphical=graphical)
    view.set_filters(report)
    await deliver(
        interaction,
        chart=(lambda: report_card(report, detail))
        if graphical and report.meter_available
        else None,
        caption=chart_caption(report, detail),
        embed=build_usage_embed(report, detail),
        view=view,
    )


async def open_usage(interaction: discord.Interaction) -> None:
    if not await _owner(interaction) or interaction.response.is_done():
        return
    if await safe_defer(interaction, ephemeral=True, thinking=True):
        await _show(interaction, 1, False, "Overview")


async def open_member_usage(interaction: discord.Interaction) -> None:
    if not await safe_defer(interaction, ephemeral=True, thinking=True):
        return
    try:
        used, limit = await usage_service.personal_limit(interaction.user.id)
        if limit:
            left = max(0, limit - used)
            reset = datetime.now(timezone.utc).replace(
                hour=0, minute=0, second=0, microsecond=0
            ) + timedelta(days=1)
            header = f"🖼️ **{left} image {'attempt' if left == 1 else 'attempts'} left today**"
            usage = f"{used} of {limit} used across all servers"
            countdown = (
                f"Resets {discord.utils.format_dt(reset, style='R')} at 00:00 UTC."
            )
            caption = f"{header} · {usage}\n{countdown}"
            text = (
                f"{header}\n`{progress_bar(used, limit)}`  {usage}\n{countdown}\n"
                "Accepted requests count even if they fail or get blocked. Shared limits also apply."
            )
        else:
            caption = text = "🖼️ **Personal image requests are disabled.**"
    except Exception:
        await interaction.edit_original_response(
            content="Your image allowance is unavailable. Please try again later."
        )
        return
    await deliver(
        interaction, chart=lambda: member_card(used, limit), caption=caption, text=text
    )

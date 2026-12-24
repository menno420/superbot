"""Owner-only monitor on the ephemeral /platform surface and the managed clock."""

from __future__ import annotations

import asyncio
import io
import logging
from contextlib import ExitStack

import discord

import config
from core.runtime.interaction_helpers import safe_defer
from services import admin_monitor as monitor
from services.health_contracts import SnapshotStatus
from views.ai.usage_charts import report_card
from views.ai.usage_delivery import render_chart

log = logging.getLogger(__name__)
_lock = asyncio.Lock()
_TITLE = "SuperBot  ·  "
_COLORS = {
    SnapshotStatus.HEALTHY: 0x51D7B5,
    SnapshotStatus.DEGRADED: 0xFFC65C,
    SnapshotStatus.CRITICAL: 0xEF6472,
    SnapshotStatus.UNKNOWN: 0x969AB2,
}
_SYSTEMS = {
    "runtime",
    "gateway",
    "database",
    "extensions",
    "tasks",
    "ai",
    "consistency",
    "startup",
    "errors",
    "diagnostics",
}


def dashboard(reading: monitor.Reading) -> discord.Embed:
    """Only allowlisted status, configuration and totals. No raw findings or logs."""
    health, usage = reading.health, reading.usage
    status = health.status if health else SnapshotStatus.UNKNOWN
    sections = (
        {s.name: s for s in health.subsystems if s.name in _SYSTEMS} if health else {}
    )
    gateway = sections.get("gateway")
    latency = gateway.facts.get("latency_ms") if gateway else None
    now = int(discord.utils.utcnow().timestamp())
    lines = [f"Checked <t:{now}:R>  ·  Next check <t:{now + monitor.INTERVAL}:R>"]
    if isinstance(latency, (int, float)):
        lines.append(f"Discord **{latency:.0f} ms**")
    embed = discord.Embed(
        title=_TITLE + status.value.title(),
        colour=_COLORS[status],
        description="\n".join(lines),
    )
    groups = []
    for state in (
        SnapshotStatus.CRITICAL,
        SnapshotStatus.DEGRADED,
        SnapshotStatus.UNKNOWN,
        SnapshotStatus.HEALTHY,
    ):
        names = [
            name.upper() if name == "ai" else name.title()
            for name, section in sections.items()
            if section.status == state
        ]
        if names:
            groups.append(f"**{state.value.title()}**  ·  " + ", ".join(names))
    embed.add_field(
        name="Service checks",
        value="\n".join(groups) or "No snapshot available",
        inline=False,
    )
    embed.add_field(name="Configuration", value=reading.settings, inline=False)
    totals = "Meter unavailable"
    if usage and usage.meter_available:
        totals = (
            f"**{usage.activity.total():,}** actions  ·  **{usage.outcomes.total():,}** provider calls"
            f"  ·  **{usage.outcomes['ok']:,}** succeeded\n"
            + (
                f"Records from {usage.first:%H:%M} UTC · partial coverage"
                if usage.first
                else "No records yet"
            )
        )
        if usage.dropped or usage.failures or usage.lag >= 30:
            totals += " · ⚠ Check meter health"
        if usage.budget:
            totals += f"\n{usage.budget.today:,} of {usage.budget.budget.daily:,} neurons reserved"
        else:
            totals += "\nImage ledger unavailable"
    embed.add_field(name="Today · all servers · UTC", value=totals, inline=False)
    embed.set_footer(
        text="/platform for checks  •  /ai usage for charts  •  Overdue? Check Railway"
    )
    return embed


def _state(embed: discord.Embed) -> tuple[str | None, ...]:
    # Compare only stable signals. Exclude timestamps, latency, usage and the PNG.
    return (
        embed.title,
        *(f.value for f in embed.fields[:2]),
        "meter down"
        if any(f.value == "Meter unavailable" for f in embed.fields)
        else "meter up",
    )


async def refresh(
    bot: discord.Client, channel: discord.TextChannel, *, actor: int | None = None
) -> bool:
    async with _lock:
        hook = await monitor.binding(channel, actor=actor)
        owner = channel.guild.owner_id
        if not hook or not owner:
            return False
        previous = None
        async for message in channel.history(limit=25):
            if (
                message.webhook_id == hook.id
                and message.embeds
                and (message.embeds[0].title or "").startswith(_TITLE)
            ):
                previous = message
                break
        reading = await monitor.collect(bot, owner)
        embed = dashboard(reading)
        usage = reading.usage
        png = None
        if (
            usage
            and usage.meter_available
            and channel.permissions_for(channel.guild.me).attach_files
        ):
            try:
                png = await render_chart(lambda: report_card(usage, "Overview"))
            except Exception as exc:
                log.warning("Monitor chart unavailable (%s)", type(exc).__name__)
        # A webhook may have been moved or revoked during a slow snapshot.
        if (
            not monitor.private(channel)
            or owner != channel.guild.owner_id
            or not any(
                h.id == hook.id and h.channel_id == channel.id
                for h in await channel.webhooks()
            )
        ):
            return False
        with ExitStack() as stack:
            files = []
            if png:
                file = discord.File(
                    io.BytesIO(png),
                    filename="overview.png",
                    description=embed.fields[-1].value,
                )
                stack.callback(file.close)
                files.append(file)
                embed.set_image(url="attachment://overview.png")
            mentions = discord.AllowedMentions.none()
            while True:
                try:
                    if previous and _state(previous.embeds[0]) == _state(embed):
                        await hook.edit_message(
                            previous.id,
                            embed=embed,
                            attachments=files,
                            allowed_mentions=mentions,
                        )
                    else:
                        await hook.send(
                            embed=embed,
                            files=files,
                            wait=True,
                            allowed_mentions=mentions,
                        )
                    break
                except discord.HTTPException as exc:
                    # Only retry a definitely rejected upload, never an ambiguous send.
                    if (
                        not files
                        or exc.status not in (400, 413)
                        or not monitor.private(channel)
                    ):
                        raise
                    files = []
                    embed.set_image(url=None)
        return True


async def clock(bot: discord.Client) -> None:
    await bot.wait_until_ready()
    while not bot.is_closed():
        if bot.is_ready():
            for guild in bot.guilds:
                if not config.is_platform_owner(guild.owner_id):
                    continue
                for channel in guild.text_channels:
                    if not monitor.candidate(channel):
                        continue
                    try:
                        await refresh(bot, channel)
                    except Exception as exc:
                        log.warning("Monitor tick failed (%s)", type(exc).__name__)
        await asyncio.sleep(monitor.INTERVAL)


class MonitorButton(discord.ui.Button):
    def __init__(self) -> None:
        super().__init__(
            label="Enable or refresh monitor", style=discord.ButtonStyle.primary, row=4
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
        channel = interaction.channel
        result = "Only the server and bot owner can enable this. Make the channel private to you and SuperBot. Allow SuperBot to view history, send messages, embed links and manage webhooks."
        if isinstance(channel, discord.TextChannel):
            try:
                if await refresh(
                    interaction.client, channel, actor=interaction.user.id
                ):
                    result = "Monitoring here every 10 minutes. Rename this channel to pause. Remove the monitor webhook in Integrations to stop."
            except Exception as exc:
                log.warning("Monitor setup failed (%s)", type(exc).__name__)
                result = "Could not refresh the dashboard. Check permissions and webhooks, then retry."
        await interaction.edit_original_response(content=result)

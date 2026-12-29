"""Owner-only monitor on the ephemeral /platform surface and the managed clock."""

from __future__ import annotations

import asyncio
import io
import logging
from collections.abc import Callable
from contextlib import ExitStack
from datetime import datetime, timedelta

import discord

import config
from core.runtime import usage
from core.runtime.interaction_helpers import safe_defer
from services import admin_monitor as monitor
from services.health_contracts import SnapshotStatus, SubsystemHealth, worst_status
from services.usage_service import Report
from services.usage_writer import midnight
from utils.usage_card import Card
from views.ai.usage_charts import daily_card, report_card
from views.ai.usage_delivery import render_chart
from views.ai.usage_report import job_summary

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
    # The snapshot only counts managed tasks. Check specific registrations below.
    "ai",
    "consistency",
    "startup",
    "errors",
    "diagnostics",
}


def _label(section: SubsystemHealth) -> str:
    """A failed consistency check is named. The names are ours, never raw findings."""
    label = section.name.upper() if section.name == "ai" else section.name.title()
    if section.name != "consistency" or section.status == SnapshotStatus.HEALTHY:
        return label
    prefix = "consistency.blocking:"
    checks = [
        f.fingerprint.removeprefix(prefix).replace("_", " ").lower()
        for f in section.findings
        if f.fingerprint.startswith(prefix)
    ]
    return f"{label} ({', '.join(checks[:3])})" if checks else label


def dashboard(reading: monitor.Reading) -> discord.Embed:
    """Only allowlisted status, configuration and totals. No raw findings or logs."""
    health, usage = reading.health, reading.usage
    status = health.status if health else SnapshotStatus.UNKNOWN
    sections = (
        {s.name: s for s in health.subsystems if s.name in _SYSTEMS} if health else {}
    )
    gateway = sections.get("gateway")
    latency = gateway.facts.get("latency_ms") if gateway else None
    checked = discord.utils.utcnow()
    now = int(checked.timestamp())
    stale = health and checked - health.generated_at > timedelta(
        seconds=monitor.INTERVAL
    )
    if stale:
        sections.clear()
        latency = None
        status = SnapshotStatus.UNKNOWN
    issues = reading.background_issues
    if issues or not usage or not usage.meter_available or usage.lag >= 30:
        status = worst_status([status, SnapshotStatus.DEGRADED])
    if health and health.partial and status == SnapshotStatus.HEALTHY:
        status = SnapshotStatus.UNKNOWN
    lines = [f"Checked <t:{now}:R>  ·  Next check <t:{now + monitor.INTERVAL}:R>"]
    if isinstance(latency, (int, float)):
        lines.append(f"Discord **{latency:.0f} ms**")
    embed = discord.Embed(
        title=_TITLE + status.value.title(),
        colour=_COLORS[status],
        description="\n".join(lines),
    )
    groups = []
    if stale:
        groups.append("Snapshot stale · open /platform for a fresh check")
    elif health and health.partial:
        groups.append("Partial snapshot · some checks unavailable")
    ai = sections.pop("ai", None)
    if ai:
        if ai.facts.get("enabled") is False:
            groups.append("**Disabled**  ·  AI")
        elif ai.status == SnapshotStatus.HEALTHY:
            groups.append(
                "**AI**  ·  "
                + (
                    "No degradation flagged · provider untested here"
                    if ai.facts.get("requests_observed")
                    else "No requests observed · availability unknown"
                )
            )
        else:
            sections["ai"] = ai
    for state in (
        SnapshotStatus.CRITICAL,
        SnapshotStatus.DEGRADED,
        SnapshotStatus.UNKNOWN,
        SnapshotStatus.HEALTHY,
    ):
        names = [
            _label(section) for section in sections.values() if section.status == state
        ]
        if names:
            groups.append(f"**{state.value.title()}**  ·  " + ", ".join(names))
    embed.add_field(
        name="Service checks",
        value="\n".join(groups) or "No snapshot available",
        inline=False,
    )
    embed.add_field(name="Configuration", value=reading.settings, inline=False)
    if issues is not None:
        embed.add_field(
            name="Background checks",
            value=(
                "\n".join(issues)
                + "\nCheck /platform and worker logs · no automatic repair here"
                if issues
                else "6 workers registered · 4 loops scheduled · delivery unverified"
            ),
            inline=False,
        )
    if reading.changes:
        embed.add_field(
            name="Last setting change", value=reading.changes[0], inline=False
        )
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
        if usage.text_calls:
            totals += "\n" + cost_label(usage)
        totals += "\n" + job_summary(usage)
        if usage.last:
            totals += f"\nLast record <t:{int(usage.last.timestamp())}:R>"
    if usage and usage.lag >= 30:
        embed.add_field(
            name="Writer delayed",
            value=f"{usage.pending:,} queued · oldest {usage.lag:,}s",
            inline=False,
        )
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
        *(
            f.value
            for f in embed.fields
            if f.name in {"Last setting change", "Background checks"}
        ),
        "delayed"
        if any(f.name == "Writer delayed" for f in embed.fields)
        else "no delay reported",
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
        now = discord.utils.utcnow()
        end = midnight(now)
        due = (
            isinstance(hook.created_at, datetime)
            and hook.created_at < end
            and now >= end + timedelta(minutes=5)
        )
        async for message in channel.history(limit=25):
            if message.webhook_id != hook.id or not message.embeds:
                continue
            title = message.embeds[0].title or ""
            if title == daily_title(end - timedelta(days=1)):
                due = False
            if previous is None and title.startswith(_TITLE):
                previous = message
            if previous and not due:
                break
        if due:
            try:
                day, prior = await monitor.daily_pair(owner, end)
                if day.meter_available and prior.meter_available:
                    summary = daily_embed(day, prior)
                    if await _publish(
                        channel,
                        owner,
                        hook,
                        summary,
                        lambda: daily_card(day, cost_label(day)),
                    ):
                        previous = None  # Keep the live board below the archive.
            except Exception as exc:
                log.warning("Daily monitor report unavailable (%s)", type(exc).__name__)
        reading = await monitor.collect(bot, owner)
        usage = reading.usage
        return await _publish(
            channel,
            owner,
            hook,
            dashboard(reading),
            (lambda: report_card(usage, "Overview"))
            if usage and usage.meter_available
            else None,
            previous,
        )


def cost_label(report: Report) -> str:
    if not report.priced_calls:
        return "Text cost unknown" if report.text_calls else "No text calls recorded"
    return f"Text estimate · ${report.estimated_nano_usd / 1e9:,.4f} USD · {report.priced_calls}/{report.text_calls} calls"


def daily_title(start: datetime) -> str:
    return f"Daily report · {start:%Y-%m-%d} UTC"


def daily_embed(day: Report, prior: Report | None = None) -> discord.Embed:
    n = day.activity.total()
    calls = day.outcomes.total()
    lines = [
        f"**{n:,} actions** · {day.activity['ok']:,} succeeded",
        f"**{calls:,} provider calls** · {day.outcomes['ok']:,} succeeded",
    ]
    lines.append(job_summary(day))
    other = [f"{v:,} {key}" for key, v in day.outcomes.most_common() if key != "ok"]
    if other:
        lines.append("Provider outcomes · " + " · ".join(other))
    if (
        prior
        and prior.meter_available
        and day.meter_available
        and prior.first
        and day.first
    ):
        lines.append(
            f"Recorded change vs prior day · {n - prior.activity.total():+,} actions · {calls - prior.outcomes.total():+,} calls"
        )
    if day.first and day.last:
        lines.append(f"Partial coverage · {day.first:%H:%M}–{day.last:%H:%M} UTC")
    else:
        lines.append("No meter records for this day")
    embed = discord.Embed(
        title=daily_title(day.start), description="\n".join(lines), colour=0x9E89FF
    )
    images = day.reservations
    image_usage = (
        f"{int(images['images']):,} image reservations · {int(images['tenths']) / 10:,.1f} neurons"
        if images
        else "Image ledger unavailable"
    )
    embed.add_field(
        name="Resource use", value=cost_label(day) + "\n" + image_usage, inline=False
    )
    embed.set_footer(
        text="Standard text rates · excludes unpriced calls and images · not an invoice"
    )
    return embed


async def _publish(
    channel: discord.TextChannel,
    owner: int,
    hook: discord.Webhook,
    embed: discord.Embed,
    chart: Callable[[], Card] | None,
    previous: discord.Message | None = None,
) -> bool:
    png = None
    if chart and channel.permissions_for(channel.guild.me).attach_files:
        try:
            png = await render_chart(chart)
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
                        username="SuperBot Monitor",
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


class MonitorDetails(discord.ui.Button):
    """Private, on-demand views. Neither path activates the webhook."""

    def __init__(self, *, history: bool) -> None:
        super().__init__(label="Change history" if history else "Daily preview", row=4)
        self.history = history

    async def callback(self, interaction: discord.Interaction) -> None:
        with usage.direct(
            interaction, "monitor.history" if self.history else "monitor.preview"
        ) as observed:
            from services import usage_service
            from views.ai.usage_delivery import deliver

            if not await safe_defer(interaction, ephemeral=True, thinking=True):
                observed.outcome = "error"
                return
            channel = interaction.channel
            owner = interaction.user.id
            if (
                not isinstance(channel, discord.TextChannel)
                or owner != channel.guild.owner_id
                or not config.is_platform_owner(owner)
                or not monitor.private(channel)
            ):
                await interaction.edit_original_response(
                    content="This report requires a private owner monitor channel."
                )
                observed.outcome = "denied"
                return
            if self.history:
                rows = await monitor.recent_changes(interaction.client, owner)
                if rows is None:
                    observed.outcome = "unavailable"
                text = (
                    "History unavailable"
                    if rows is None
                    else "\n".join(rows) or "No audited changes recorded"
                )
                embed = discord.Embed(
                    title="Recent setting changes", description=text, colour=0x9E89FF
                )
                embed.set_footer(
                    text="Latest 12 audited settings · values and member identities omitted"
                )
                await interaction.edit_original_response(
                    embed=embed, allowed_mentions=discord.AllowedMentions.none()
                )
            else:
                report = await usage_service.overview(owner)
                if not report.meter_available:
                    await interaction.edit_original_response(
                        content="Meter unavailable. Try again shortly."
                    )
                    observed.outcome = "unavailable"
                    return
                preview = daily_embed(report)
                await deliver(
                    interaction,
                    chart=lambda: daily_card(report, cost_label(report)),
                    caption=f"**Today so far · preview**\n{preview.description}\n{preview.fields[0].value}",
                    embed=preview,
                )

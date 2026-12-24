"""Private, read-only AI panel pages. Every entry and callback rechecks ownership."""

from __future__ import annotations

from collections import Counter
from datetime import timedelta

import discord

import config
from core.runtime.interaction_helpers import safe_defer
from services import usage_service
from views.ai.image_budget import open_image_budget


def _top(counter: Counter[str], limit: int = 5) -> str:
    return (
        "\n".join(f"{n:,}  {label}" for label, n in counter.most_common(limit))[:1000]
        or "None observed"
    )


def _line(counter: Counter[str]) -> str:
    return (
        " · ".join(f"{n:,} {label}" for label, n in counter.most_common())
        or "None observed"
    )


def build_usage_embed(
    r: usage_service.Report, detail: str = "Overview"
) -> discord.Embed:
    span = "Today" if r.days == 1 else f"{r.days} days"
    scope = "This server" if r.guild_only else "All servers and worker"
    embed = discord.Embed(
        title=f"Usage · {span} · {detail}",
        color=discord.Color.blurple(),
        description=f"{scope} · since {r.start:%d %b %Y} 00:00 UTC",
    )

    def add(name: str, value: str) -> None:
        embed.add_field(name=name, value=value[:1024], inline=False)

    if not r.meter_available:
        add(
            "Usage history unavailable",
            "Try again later. The image ledger is read separately.",
        )
    elif detail.startswith(("Provider · ", "Feature · ")):
        add("Outcomes in this selection", _top(r.breakdowns.get(detail, Counter()), 14))
    elif detail == "Activity":
        add("Commands, interactions and jobs", _top(r.features, 18))
        add("Task outcomes · counted separately", _top(r.tasks, 12))
        add("Pipeline decisions", _top(r.stages, 6))
    elif detail == "Providers":
        add("Provider calls by task, model and outcome", _top(r.attempts, 14))
        if r.slowest_ms is not None:
            add("Longest observed call", f"{r.slowest_ms:,} ms")
    elif detail == "Images":
        add("Admission and delivery", _top(r.images, 12))
        add(
            "Moderation and generation",
            _top(
                Counter(
                    {
                        k: v
                        for k, v in r.attempts.items()
                        if k.startswith(("image.", "moderation."))
                    }
                ),
                10,
            ),
        )
    else:
        add(f"{r.activity.total():,} operations · {_line(r.kinds)}", _line(r.activity))
        add("Most used", _top(r.features))
        add(
            f"{r.providers.total():,} provider calls · HTTP or SDK",
            _line(r.providers) + "\n" + _line(r.outcomes),
        )
        if r.tasks:
            add("Separate task outcomes", _top(r.tasks, 4))
        if r.peak_rss is not None:
            busy = str(r.peak_busy) if r.peak_busy is not None else "unknown"
            add(
                "Sampled worker peaks",
                f"{r.peak_rss / 1048576:.1f} MiB memory · {busy} busy DB connections",
            )

    if r.text_calls and detail in ("Overview", "Providers"):

        def token(key: str) -> str:
            return f"{r.tokens[key]:,}" if key in r.tokens else "–"

        add(
            "Reported tokens · known fields only",
            f"Fresh {token('fresh')} · Cache read {token('cached')} · Write {token('written')} · Output {token('output')}\n"
            f"Input including cache {token('input_total')} · {r.incomplete}/{r.text_calls} calls with missing fields",
        )
    if detail in ("Overview", "Images"):
        ledger = r.reservations
        reserved = (
            f"{int(ledger['images']):,} admitted · {int(ledger['tenths']) / 10:,.1f} neurons reserved"
            if ledger is not None
            else "Reservations unavailable"
        )
        estimate = f"{r.tenths / 10:,.1f}" if r.tenths is not None else "unknown"
        add(
            "Images · separate estimates",
            f"{reserved}\n{estimate} neurons modeled from HTTP 200 responses. Do not add these figures.",
        )
        if r.budget:
            b = r.budget
            tomorrow = r.start + timedelta(days=r.days)
            new_month = (tomorrow - timedelta(days=1)).replace(day=1) + timedelta(
                days=32
            )
            add(
                "Bot-wide capacity left · approximate neurons",
                f"{max(0, b.budget.daily - b.today):,} / {b.budget.daily:,} today · resets {tomorrow:%d %b}\n"
                f"{max(0, b.budget.monthly - b.month):,} / {b.budget.monthly:,} this month · resets 01 {new_month:%b} at 00:00 UTC",
            )
        else:
            add("Bot-wide capacity", "Image budget unavailable")
    coverage = (
        f"{r.first:%d %b %H:%M} – {r.last:%d %b %H:%M} UTC"
        if r.first and r.last
        else "No retained observations"
    )
    add(
        "Observed range · partial coverage",
        f"{coverage}\nWorker since restart · {r.pending} queued · {r.lag}s lag · {r.dropped} unconfirmed · {r.failures} write errors",
    )
    embed.set_footer(
        text="Only instrumented activity is shown. SDK-internal retries and actual charges are unknown."
    )
    return embed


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
        self, days: int = 1, local: bool = False, detail: str = "Overview"
    ) -> None:
        super().__init__(timeout=300)
        self.days, self.local, self.detail = days, local, detail
        for child in self.children:
            if (
                isinstance(child, discord.ui.Button)
                and child.label == "This server"
                and local
            ):
                child.label = "All servers"

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await _owner(interaction)

    async def refresh(
        self,
        interaction: discord.Interaction,
        *,
        days: int | None = None,
        toggle: bool = False,
        detail: str | None = None,
    ) -> None:
        if not await _owner(interaction):
            return
        local = self.local != toggle
        if local and interaction.guild_id is None:
            await interaction.response.send_message(
                "Open this page in a server to filter it.", ephemeral=True
            )
            return
        if not await safe_defer(interaction):
            return
        await _show(interaction, days or self.days, local, detail or self.detail)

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

    @discord.ui.button(label="This server", row=0)
    async def here(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await self.refresh(interaction, toggle=True)

    @discord.ui.button(label="Image budget", row=0, style=discord.ButtonStyle.primary)
    async def budget(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        if await _owner(interaction):
            await open_image_budget(interaction)

    @discord.ui.select(
        placeholder="Choose a breakdown",
        row=1,
        options=[
            discord.SelectOption(label=label)
            for label in ("Overview", "Activity", "Providers", "Images")
        ],
    )
    async def section(
        self, interaction: discord.Interaction, select: discord.ui.Select
    ) -> None:
        await self.refresh(interaction, detail=select.values[0])


async def _show(
    interaction: discord.Interaction, days: int, local: bool, detail: str
) -> None:
    report = await usage_service.overview(
        interaction.user.id, days, interaction.guild_id if local else None
    )
    view = UsageView(days, local, detail)
    for provider, _ in report.providers.most_common(6):
        view.section.add_option(label=f"Provider · {provider}")
    for feature, _ in report.features.most_common(12):
        view.section.add_option(label=f"Feature · {feature}")
    await interaction.edit_original_response(
        embed=build_usage_embed(report, detail), view=view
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
        text = (
            f"**Your images today** · {used} of {limit} attempts across all servers. "
            f"{max(0, limit - used)} left on your personal limit. Resets at 00:00 UTC.\n"
            "Admitted attempts count even if blocked or unsuccessful. Shared limits also apply."
        )
    except Exception:
        text = "Your image allowance is unavailable. Please try again later."
    await interaction.edit_original_response(content=text)

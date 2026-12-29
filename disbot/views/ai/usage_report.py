"""Discord presentation of the existing usage projection. No reads or policy here."""

from __future__ import annotations

from collections import Counter
from datetime import timedelta

import discord

from core.runtime.component_registry import progress_bar, stats_block
from services.usage_service import Report

IMAGE_CHECKS = ("moderation.upload · ", "moderation.prompt · ", "moderation.output · ")

SECTIONS = {
    "Overview": ("📊", "Activity, provider calls and image budget"),
    "Activity": ("⚡", "Commands, controls, scheduled jobs and AI tasks"),
    "Games & economy": ("🎮", "Game outcomes, XP awards and settled transactions"),
    "Providers": ("🌐", "External calls, timeouts and reported tokens"),
    "Images": ("🖼️", "Reservations, safety checks and delivery"),
    "Meter health": ("🩺", "Data coverage, writes and worker resources"),
}
_NAMES = {
    "openai": "OpenAI",
    "anthropic": "Anthropic",
    "cloudflare": "Cloudflare",
    "youtube": "YouTube",
    "btd6": "BTD6",
    "paragon": "Paragon",
    "media.purge": "Media cleanup",
    "automation.run": "Scheduled automation",
    "youtube.metadata": "YouTube metadata",
    "btd6.api": "BTD6 API",
    "image.modal": "Image form",
    "image.quick": "Quick image",
    "image.quality": "Quality image",
    "image.admitted": "Request accepted",
    "image.manual.quick": "Quick image request",
    "image.manual.quality": "Quality image request",
    "image.adventure": "Adventure illustration",
    "image.adventure.cached": "Saved Adventure illustration",
    "moderation.prompt": "Prompt check",
    "moderation.story": "Story check",
    "text.adventure.tell": "Adventure story",
    "text.image.fight_check": "Fantasy fight check",
    "text.image.portrait_check": "Portrait check",
    "text.general": "AI chat",
    "adventure.component": "Adventure controls",
    "moderation.output": "Generated image check",
    "moderation.upload": "Upload check",
    "budget": "Allowance",
    "delivery": "Delivery",
}
_OUTCOMES = {
    "ok": "succeeded",
    "timeout": "timed out",
    "error": "failed",
    "limited": "rate limited",
    "cached": "from cache",
}
_KINDS = {"command": "command", "interaction": "interaction", "job": "background job"}


def display_name(key: str) -> str:
    """Keep canonical command names and model IDs recognizable."""
    if key in _NAMES:
        return _NAMES[key]
    if "." in key and not key.startswith(("gpt-", "claude-", "@cf/", "omni-")):
        return key.replace("_", " ").replace(".", " / ")
    return key


def outcome_name(key: str) -> str:
    return _OUTCOMES.get(key, key).capitalize()


def selection_label(detail: str) -> str:
    kind, sep, key = detail.partition(" · ")
    return kind + sep + display_name(key) if sep else detail


def _count(n: int, unit: str) -> str:
    return f"**{n:,}** {unit}{'' if n == 1 else 's'}"


def _outcomes(items: Counter[str]) -> str:
    return "  ·  ".join(
        f"{'⚠️ ' if key in {'timeout', 'error'} else ''}**{n:,}** {_OUTCOMES.get(key, key)}"
        for key, n in items.most_common()
    )


def _ranked(items: Counter[str], limit: int) -> str:
    """Keep complete lines inside one field, including models with long names."""
    lines: list[str] = []
    for label, n in items.most_common(limit):
        words = label.split(" · ")
        if len(words) > 1:
            words[-1] = _OUTCOMES.get(words[-1], words[-1])
        if len(words) == 3 and words[0].startswith(words[1] + "."):
            # The service uses the provider as a fallback for an absent model.
            words.pop(1)
        title = " · ".join(display_name(word) for word in words)
        line = f"**{n:,}**  {title}"
        if len("\n".join([*lines, line])) > 980:
            break
        lines.append(line)
    if len(lines) < len(items):
        lines.append(f"*Showing {len(lines)} of {len(items):,} entries*")
    return "\n".join(lines)


def _tokens(r: Report, full: bool) -> str:
    def value(key: str) -> str:
        return f"**{r.tokens[key]:,}**" if key in r.tokens else "—"

    text = f"Input {value('input_total')} including cache  ·  Output {value('output')}"
    if full:
        text += f"\nFresh {value('fresh')}  ·  Cache read {value('cached')}  ·  Cache write {value('written')}"
    if r.incomplete:
        text += f"\nPartial data on {r.incomplete:,} of {r.text_calls:,} calls."
    if "—" in text:
        text += "\n— means unreported."
    return text


def job_summary(report: Report) -> str:
    """Subset of actions. Fixed labels only, including when a new job is added."""
    if not report.meter_available:
        return "Scheduled work · records unavailable"
    if not report.jobs:
        return "Scheduled work · no runs recorded"
    problems = []
    for outcome in (
        "error",
        "timeout",
        "unavailable",
        "degraded",
        "limited",
        "cancelled",
        "denied",
        "blocked",
    ):
        count = sum(
            n for key, n in report.jobs.items() if key.endswith(" · " + outcome)
        )
        if count:
            problems.append(f"{count:,} {outcome}")
    detail = " · ".join(problems) or "no flagged outcomes"
    return f"Jobs within actions · {report.jobs.total():,} recorded · {detail}"


def _week(r: Report) -> str:
    """Only multi-day reports have daily buckets. Gaps are not zeroes."""
    lines = []
    for index in range(7):
        day = r.start + timedelta(days=index)
        sample = r.timeline.get(index)
        counts = (
            f"{sample.actions:,} actions · {sample.calls:,} calls"
            if sample
            else "no records"
        )
        lines.append(f"**{day:%d %b}**  {counts}" + (" · so far" if index == 6 else ""))
    return "\n".join(lines)


def _range(r: Report) -> str:
    if not r.meter_available:
        return "Coverage unknown"
    if not r.first or not r.last:
        return "No meter records in this period"
    end = "%H:%M" if r.first.date() == r.last.date() else "%d %b %H:%M"
    return f"Partial coverage · {r.first:%d %b %H:%M} – {r.last:{end}} UTC"


def _image_summary(r: Report, full: bool) -> str:
    if r.reservations is None:
        text = "Image reservations unavailable"
    else:
        n = int(r.reservations["images"])
        reserved = int(r.reservations["tenths"]) / 10
        text = f"{_count(n, 'request')} accepted · **{reserved:,.1f}** neurons reserved"
    if r.tenths is not None:
        text += f"\nEstimated generation use · **{r.tenths / 10:,.1f}** neurons"
    elif full:
        text += "\nNo generation estimate for this period."
    if full:
        text += "\nReservations can predate tracking."
        if r.tenths is not None and r.reservations is not None:
            text += " The two estimates overlap."
    return text


def _budget(r: Report) -> str:
    b = r.budget
    if b is None:
        return "Image budget unavailable"
    tomorrow = r.start + timedelta(days=r.days)
    next_month = (tomorrow - timedelta(days=1)).replace(day=1) + timedelta(days=32)
    return (
        f"{budget_meter(b.today, b.budget.daily)} today\n"
        f"{budget_meter(b.month, b.budget.monthly)} this month\n"
        f"Daily reset at 00:00 UTC · Monthly on 01 {next_month:%b}"
    )


def budget_meter(used: int, limit: int) -> str:
    """Pair the shared bar with absolute headroom, including a disabled limit."""
    if not limit:
        return "Disabled · **0** left"
    return f"`{progress_bar(used, limit)}`  **{max(0, limit - used):,}** left"


def chart_caption(r: Report, detail: str) -> str:
    """Keep warnings, coverage and context visible with the image collapsed."""
    lines = []
    if r.dropped or r.failures or r.lag >= 30:
        lines.append("⚠️ Some activity may be missing. See **Meter health**.")
    if detail == "Activity":
        lines.append(job_summary(r))
    if detail == "Overview":
        if r.features:
            lines.append(
                "**Most used** · "
                + " · ".join(
                    f"{display_name(k)} **{n:,}**" for k, n in r.features.most_common(3)
                )
            )
        if r.reservations is not None:
            lines.append(
                f"**{int(r.reservations['images']):,}** image requests accepted · budget bars show bot-wide reservations"
            )
        else:
            lines.append("Image reservations unavailable.")
    elif detail == "Games & economy":
        lines.append(
            f"{r.game_results.total():,} game outcomes · {r.awards.total():,} XP awards · {r.economy.total():,} transactions · separate from actions"
        )
    elif detail == "Images":
        lines.append(_image_summary(r, True))
    elif detail == "Providers" and r.text_calls:
        lines.append(_tokens(r, True))
    elif detail.startswith(("Provider · ", "Feature · ")):
        lines.append(f"**{selection_label(detail)}**")
        if not r.breakdowns.get(detail):
            lines.append("No records for this selection. Try another period or scope.")
    elif detail == "Meter health":
        lines.append(
            "Worker figures cover all servers. Write counters reset on restart."
        )
    if r.days > 1:
        lines.append("Includes today so far · gaps do not imply zero activity.")
    lines.append(f"-# {_range(r)}")
    return "\n".join(lines)


def build_usage_embed(r: Report, detail: str = "Overview") -> discord.Embed:
    overview = detail == "Overview"
    health = detail == "Meter health"
    day = r.start + timedelta(days=r.days - 1)
    span = (
        f"Today, {day:%d %b}"
        if r.days == 1
        else f"{r.days} days · {r.start:%d %b} – {day:%d %b} so far"
    )
    scope = "This server" if r.guild_only else "All servers & background jobs"
    title = "SuperBot usage" if overview else selection_label(detail)
    icon = SECTIONS[detail][0] if detail in SECTIONS else "🔎"
    warning = bool(r.dropped or r.failures or r.lag >= 30)
    fields: list[tuple[str, str, bool]] = []

    def add(name: str, text: str) -> None:
        if text:
            fields.append((name, text, False))

    if not r.meter_available:
        add(
            "⚠️ Usage history unavailable",
            "Try Refresh shortly. Image reservations are read separately.",
        )
    if warning and not health:
        add(
            "⚠️ Some activity may be missing",
            "Check Meter health for delayed or failed writes.",
        )

    if r.meter_available and (overview or detail == "Activity"):
        kinds = "  ·  ".join(
            _count(r.kinds[k], name) for k, name in _KINDS.items() if r.kinds[k]
        )
        if kinds:
            count = r.activity.total()
            add(
                f"⚡ {count:,} {'action' if count == 1 else 'actions'}",
                f"{kinds}\n{_outcomes(r.activity)}",
            )
            add("Most used", _ranked(r.features, 3 if overview else 18))
        else:
            add("⚡ Activity", "No commands, interactions or jobs recorded here yet.")
        if not overview:
            add("Scheduled outcomes", job_summary(r))
            if r.days == 7:
                add("Daily records · UTC · coverage may vary", _week(r))
            add("Task results · counted separately", _ranked(r.tasks, 12))
            add("Scheduled runs · included in actions", _ranked(r.jobs, 12))
            add("Message processing", _ranked(r.stages, 6))

    if r.meter_available and detail == "Games & economy":
        add(
            "How to read this",
            "A cast and a catch are separate outcomes. One match can grant several XP awards. Transactions count operations. These totals overlap.",
        )
        add(
            f"Game outcomes · {r.game_results.total():,}",
            _ranked(r.game_results, 30) or "No recorded game outcomes.",
        )
        add(
            f"XP awards · {r.awards.total():,}",
            _ranked(r.awards, 20) or "No recorded XP awards.",
        )
        add(
            f"Completed transactions · {r.economy.total():,}",
            _ranked(r.economy, 20) or "No recorded transactions.",
        )

    if r.meter_available and (overview or detail == "Providers"):
        total = r.providers.total()
        if total:
            header = f"🌐 {total:,} {'call' if total == 1 else 'calls'}"
            if len(r.providers) == 1:
                add(
                    f"{header} to {display_name(next(iter(r.providers)))}",
                    _outcomes(r.outcomes),
                )
            else:
                names = "  ·  ".join(
                    f"{display_name(k)} **{n:,}**" for k, n in r.providers.most_common()
                )
                add(f"{header} to providers", f"{names}\n{_outcomes(r.outcomes)}")
        else:
            add("🌐 Provider calls", "No external calls recorded here.")
        if not overview:
            add("Calls by task and model", _ranked(r.attempts, 14))
            if r.slowest_ms is not None:
                add("Slowest call", f"{r.slowest_ms / 1000:,.2f} seconds")
        if r.text_calls:
            add("Reported AI tokens", _tokens(r, not overview))

    if overview or detail == "Images":
        add("🖼️ Image requests", _image_summary(r, not overview))
        if not overview and r.meter_available:
            add("Allowance and delivery", _ranked(r.images, 12))
            attempts = Counter(
                {
                    k: v
                    for k, v in r.attempts.items()
                    if k.startswith(("image.", *IMAGE_CHECKS))
                }
            )
            add("Safety checks and generation", _ranked(attempts, 10))
        add("📊 Bot-wide budget · neurons reserved", _budget(r))
    elif health:
        add(
            "Writer since restart · bot-wide",
            f"**{r.pending:,}** queued  ·  **{r.lag:,}s** delay\n"
            f"**{r.dropped:,}** unconfirmed  ·  {_count(r.failures, 'write error')}",
        )
        if r.guild_only:
            add("Worker resources", "Switch to All servers for worker samples.")
        elif r.peak_rss is not None:
            busy = str(r.peak_busy) if r.peak_busy is not None else "unknown"
            add(
                "Sampled worker peaks",
                f"**{r.peak_rss / 1048576:.1f} MiB** memory · **{busy}** busy DB connections",
            )
        add(
            "What gets counted",
            "Only tracked actions and calls appear here. Some buttons and automatic retries are outside coverage. Actual charges are unknown.",
        )
    elif detail.startswith(("Provider · ", "Feature · ")) and r.meter_available:
        data = r.breakdowns.get(detail, Counter())
        result = (
            _outcomes(data) if detail.startswith("Feature · ") else _ranked(data, 14)
        )
        add(
            "Results",
            result or "No records for this selection. Try another period or scope.",
        )

    return stats_block(
        f"{icon}  {title}",
        fields,
        discord.Color.orange().value
        if warning or not r.meter_available
        else discord.Color.blurple().value,
        description=f"**{scope}**  ·  {span} UTC",
        footer=_range(r),
    )

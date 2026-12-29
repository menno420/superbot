"""Private diagnostics projections over the meter and authoritative image budget."""

from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import config
from core.runtime.ai import image_budget
from services import ai_gateway
from services.usage_writer import midnight, writer
from utils.db import usage as db

# Standard text rates in nano-USD per token, 2026-12-29. See
# docs/operations/usage-meter.md for source links and exclusions.
# Order: fresh input, cache read, cache write, output.
_RATES = {
    ("openai", "gpt-4o-mini"): (150, 75, 0, 600),
    ("openai", "gpt-5.4-mini"): (750, 75, 0, 4500),
    ("anthropic", "claude-haiku-4-5"): (1000, 100, 1250, 5000),
    ("anthropic", "claude-haiku-4-5-20251001"): (1000, 100, 1250, 5000),
    ("anthropic", "claude-sonnet-4-6"): (3000, 300, 3750, 15000),
    ("anthropic", "claude-sonnet-5-6"): (2000, 100, 2500, 10000),
}


def _rates_for(key: tuple[str, str], inputs: int) -> tuple[int, int, int, int] | None:
    if key == ("anthropic", "claude-haiku-5-5"):
        if inputs > 1_000_000:
            return None
        return (500, 50, 625, 2500) if inputs > 100_000 else (100, 10, 125, 500)
    if key == ("openai", "gpt-6-luna"):
        if inputs > 1_050_000:
            return None
        return (200, 20, 250, 750) if inputs > 272_000 else (100, 10, 125, 500)
    if key == ("openai", "gpt-6.2-sol"):
        if inputs > 1_050_000:
            return None
        if inputs > 272_000:
            return (4000, 200, 5000, 15000)
        return (2000, 100, 2500, 10000)
    return _RATES.get(key)


def _text_estimate(row: dict[str, Any]) -> int | None:
    """Nano-USD for complete calls sharing one rate, never a provider debit."""
    key = row["provider"], row["model"]
    single = row["input_total"] if row["n"] == 1 else None
    low, high = row.get("min_input", single), row.get("max_input", single)
    if low is None or high is None or low <= 0 or high < low:
        return None
    rates = _rates_for(key, high)
    if not rates or _rates_for(key, low) != rates:
        return None
    # A missing write count is normal only for models without a write charge.
    counts = (row["fresh"], row["cached"], row["written"], row["output"])
    if rates[2] == 0:
        if row["written"]:
            return None
        counts = (row["fresh"], row["cached"], 0, row["output"])
    if any(value is None or value < 0 for value in counts):
        return None
    if sum(counts[:3]) != row["input_total"]:
        return None
    return sum(int(n) * rate for n, rate in zip(counts, rates, strict=True))


@dataclass(frozen=True)
class Interval:
    actions: int
    calls: int
    rss: int | None
    busy: int | None


@dataclass
class Report:
    days: int
    start: datetime
    guild_only: bool
    first: datetime | None = None
    last: datetime | None = None
    activity: Counter[str] = field(default_factory=Counter)
    features: Counter[str] = field(default_factory=Counter)
    kinds: Counter[str] = field(default_factory=Counter)
    providers: Counter[str] = field(default_factory=Counter)
    outcomes: Counter[str] = field(default_factory=Counter)
    attempts: Counter[str] = field(default_factory=Counter)
    breakdowns: dict[str, Counter[str]] = field(default_factory=dict)
    tasks: Counter[str] = field(default_factory=Counter)
    games: Counter[str] = field(default_factory=Counter)
    economy: Counter[str] = field(default_factory=Counter)
    jobs: Counter[str] = field(default_factory=Counter)
    images: Counter[str] = field(default_factory=Counter)
    stages: Counter[str] = field(default_factory=Counter)
    tokens: dict[str, int] = field(default_factory=dict)
    incomplete: int = 0
    text_calls: int = 0
    priced_calls: int = 0
    estimated_nano_usd: int = 0
    tenths: int | None = None
    peak_rss: int | None = None
    peak_busy: int | None = None
    slowest_ms: int | None = None
    reservations: dict[str, Any] | None = None
    budget: ai_gateway.ImageUsageReport | None = None
    meter_available: bool = True
    pending: int = 0
    lag: int = 0
    dropped: int = 0
    failures: int = 0
    timeline: dict[int, Interval] = field(default_factory=dict)

    @property
    def game_results(self) -> Counter[str]:
        return Counter({k: n for k, n in self.games.items() if not k.startswith("xp.")})

    @property
    def awards(self) -> Counter[str]:
        return Counter(
            {
                k.removeprefix("xp."): n
                for k, n in self.games.items()
                if k.startswith("xp.")
            }
        )

    def add(self, row: dict[str, Any]) -> None:
        # Time buckets and detail rows cover the same events. Never add both.
        if row.get("bucket") is not None:
            self.timeline[int(row["bucket"])] = Interval(
                int(row["actions"] or 0),
                int(row["calls"] or 0),
                row["peak_rss"],
                row["peak_busy"],
            )
            return
        kind, name, outcome = row["kind"], row["feature"], row["outcome"]
        n = int(row["n"])
        self.first = min(self.first or row["first_at"], row["first_at"])
        self.last = max(self.last or row["last_at"], row["last_at"])
        if kind in {"command", "interaction", "job"}:
            self.kinds[kind] += n
            self.activity[outcome] += n
            if kind == "job":
                self.jobs[f"{name} · {outcome}"] += n
            self.features[name] += n
            self.breakdowns.setdefault(f"Feature · {name}", Counter())[outcome] += n
        elif kind == "provider":
            self.providers[row["provider"]] += n
            self.outcomes[outcome] += n
            label = row["model"] or row["provider"]
            attempt = f"{name} · {label} · {outcome}"
            self.attempts[attempt] += n
            self.breakdowns.setdefault(f"Provider · {row['provider']}", Counter())[
                attempt
            ] += n
            if row["slowest_ms"] is not None:
                self.slowest_ms = max(self.slowest_ms or 0, int(row["slowest_ms"]))
            if name.startswith("text."):
                self.text_calls += n
                incomplete = (
                    n if row.get("prompt_band") == -1 else int(row.get("incomplete", 0))
                )
                self.incomplete += incomplete
                estimate = None if incomplete else _text_estimate(row)
                if estimate is not None:
                    self.estimated_nano_usd += estimate
                    self.priced_calls += n
                for key in ("fresh", "cached", "written", "output", "input_total"):
                    if row[key] is not None:
                        self.tokens[key] = self.tokens.get(key, 0) + int(row[key])
            if row["tenths"] is not None:
                self.tenths = (self.tenths or 0) + int(row["tenths"])
        elif kind == "task" and name.startswith("game."):
            self.games[name.removeprefix("game.")] += n
        elif kind == "task" and name.startswith("economy."):
            self.economy[name.removeprefix("economy.")] += n
        elif kind == "task":
            self.tasks[f"{name} · {outcome}"] += n
        elif kind in {"budget", "delivery"}:
            self.images[f"{kind} · {name} · {outcome}"] += n
        elif kind == "stage":
            self.stages[f"{name} · {outcome}"] += n
        elif kind == "sample":
            if row["peak_rss"] is not None:
                self.peak_rss = max(self.peak_rss or 0, int(row["peak_rss"]))
            if row["peak_busy"] is not None:
                self.peak_busy = max(self.peak_busy or 0, int(row["peak_busy"]))


async def overview(viewer: int, days: int = 1, guild: int | None = None) -> Report:
    if not config.is_platform_owner(viewer):
        raise PermissionError
    if days not in {1, 7, 30}:
        raise ValueError("Invalid reporting window")
    end = datetime.now(timezone.utc)
    start = midnight(end) - timedelta(days=days - 1)
    report = Report(
        days,
        start,
        guild is not None,
        pending=len(writer.pending),
        dropped=writer.dropped,
        failures=writer.failures,
        lag=writer.lag,
    )
    await asyncio.gather(_populate(report, end, guild), _live_budget(report))
    return report


async def _live_budget(report: Report) -> None:
    try:
        report.budget = await asyncio.wait_for(ai_gateway.image_usage_report(), 5)
    except Exception:
        report.budget = None


async def _populate(report: Report, end: datetime, guild: int | None) -> None:
    start = report.start
    rows: list[dict[str, Any]] | BaseException
    reservations: dict[str, Any] | BaseException
    rows, reservations = await asyncio.gather(
        asyncio.wait_for(db.summary(start, end, guild), 5),
        asyncio.wait_for(db.reservations(start, end, guild), 5),
        return_exceptions=True,
    )
    if isinstance(rows, list):
        for row in rows:
            report.add(row)
    else:
        report.meter_available = False
    if isinstance(reservations, dict):
        report.reservations = reservations


async def closed_day(viewer: int, end: datetime) -> Report:
    """One completed UTC day. Never attach the current live image balance."""
    if not config.is_platform_owner(viewer):
        raise PermissionError
    if (
        end.tzinfo is None
        or end != midnight(end.astimezone(timezone.utc))
        or end > datetime.now(timezone.utc)
    ):
        raise ValueError("Expected a past UTC midnight")
    end = end.astimezone(timezone.utc)
    start = end - timedelta(days=1)
    report = Report(1, start, False)
    await _populate(report, end, None)
    return report


async def personal_limit(viewer: int) -> tuple[int, int]:
    return await asyncio.wait_for(
        db.member_images(viewer), 5
    ), image_budget.current().member_images

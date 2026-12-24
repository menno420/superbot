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
    images: Counter[str] = field(default_factory=Counter)
    stages: Counter[str] = field(default_factory=Counter)
    tokens: dict[str, int] = field(default_factory=dict)
    incomplete: int = 0
    text_calls: int = 0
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
                self.incomplete += int(row["incomplete"])
                for key in ("fresh", "cached", "written", "output", "input_total"):
                    if row[key] is not None:
                        self.tokens[key] = self.tokens.get(key, 0) + int(row[key])
            if row["tenths"] is not None:
                self.tenths = (self.tenths or 0) + int(row["tenths"])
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
    # Independent reads: the budget stays useful even if a migration is missing.
    rows: list[dict[str, Any]] | BaseException
    reservations: dict[str, Any] | BaseException
    budget: ai_gateway.ImageUsageReport | BaseException
    rows, reservations, budget = await asyncio.gather(
        asyncio.wait_for(db.summary(start, end, guild), 5),
        asyncio.wait_for(db.reservations(start, end, guild), 5),
        ai_gateway.image_usage_report(),
        return_exceptions=True,
    )
    if isinstance(rows, list):
        for row in rows:
            report.add(row)
    else:
        report.meter_available = False
    if isinstance(reservations, dict):
        report.reservations = reservations
    if isinstance(budget, ai_gateway.ImageUsageReport):
        report.budget = budget
    return report


async def personal_limit(viewer: int) -> tuple[int, int]:
    return await asyncio.wait_for(
        db.member_images(viewer), 5
    ), image_budget.current().member_images

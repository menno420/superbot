"""Translate the private usage projection into the shared illustrated card layout."""

from __future__ import annotations

from collections import Counter
from datetime import timedelta

from services.ai_gateway import ImageUsageReport
from services.usage_service import Report
from utils.usage_card import (
    BLUE,
    GOLD,
    MINT,
    PURPLE,
    RED,
    Card,
    Dial,
    Reading,
    Section,
    Trend,
)
from views.ai.usage_report import (
    IMAGE_CHECKS,
    display_name,
    outcome_name,
    selection_label,
)

_COLORS = (BLUE, PURPLE, MINT)
_KINDS = {
    "command": "Commands",
    "interaction": "Interactions",
    "job": "Background jobs",
}


def _percent(used: int, limit: int) -> str:
    if limit <= 0:
        return "Off"
    if 0 < used * 200 <= limit:
        return "<1%"
    if used < limit and used * 200 >= 199 * limit:
        return ">99%"
    return f"{min(1, used / limit):.0%}"


def _results(outcomes: Counter[str], unit: str) -> Dial:
    """Keep distinct outcomes in the text report. Combine the long tail here."""
    total = outcomes.total()
    ok = outcomes["ok"]
    if not total:
        return Dial("—", "no data", f"No {unit}", ())
    rest = Counter({k: v for k, v in outcomes.items() if k != "ok"})
    rows = [Reading("Succeeded", f"{ok:,}", MINT, ok / total)]
    for i, (name, count) in enumerate(rest.most_common(2)):
        if i == 1 and len(rest) > 2:
            name, count = "other", rest.total() - rest.most_common(1)[0][1]
        rows.append(
            Reading(
                outcome_name(name),
                f"{count:,}",
                GOLD if i == 0 else RED,
                count / total,
            )
        )
    noun = unit.removesuffix("s") if total == 1 else unit
    return Dial(_percent(ok, total), "succeeded", f"{total:,} {noun}", tuple(rows))


def _ranked(title: str, items: Counter[str], *, fixed: bool = False) -> Section:
    top = list(items.items()) if fixed else items.most_common(3)
    peak = max(items.values(), default=0) or 1
    return Section(
        title,
        tuple(
            Reading(display_name(label), f"{n:,}", color, n / peak)
            for (label, n), color in zip(top, _COLORS, strict=False)
        ),
        hint=f"Top 3 of {len(items)}" if len(items) > 3 else "",
        empty="No events recorded in this period.",
    )


def _trend(r: Report, key: str) -> Section:
    daily = r.days != 1
    title, color = {
        "actions": ("Actions", PURPLE),
        "calls": ("Provider calls", BLUE),
        "rss": ("Peak memory · MiB", MINT),
        "busy": ("Busy connections", BLUE),
    }[key]
    hint = "Daily" if daily else "15 min · UTC"
    slots = {}
    for i, sample in r.timeline.items():
        if key == "rss":
            if sample.rss is not None:
                slots[i] = round(sample.rss / 1048576)
        elif key == "busy":
            if sample.busy is not None:
                slots[i] = sample.busy
        else:
            slots[i] = sample.actions if key == "actions" else sample.calls
    if not slots:
        return Section(title, hint=hint, empty="No samples in this period.")
    lo, hi = min(slots), max(slots)

    def tick(i: int) -> str:
        when = r.start + timedelta(minutes=i * (1440 if daily else 15))
        return when.strftime("%d %b" if daily else "%H:%M")

    return Section(
        title,
        hint=hint,
        trend=Trend(
            tuple(slots.get(i) for i in range(lo, hi + 1)), tick(lo), tick(hi), color
        ),
    )


def _quota(label: str, used: int, limit: int, index: int) -> Reading:
    return Reading(
        label,
        _percent(used, limit),
        (GOLD, BLUE, PURPLE, MINT)[index],
        used / limit if limit else 0,
    )


def _budget(b: ImageUsageReport | None) -> tuple[Section, str]:
    if b is None:
        return Section(
            "Image budget", empty="Reservations unavailable"
        ), "Try Refresh shortly"
    daily = b.budget.daily
    note = (
        f"{max(0, daily - b.today):,} of {daily:,} neurons left today"
        if daily
        else "Daily image budget disabled"
    )
    return Section(
        "Image budget",
        (
            _quota("Today", b.today, daily, 0),
            _quota("This month", b.month, b.budget.monthly, 1),
        ),
        hint="Bot-wide",
    ), note


def _capacity(used: int, limit: int, unit: str) -> Dial:
    left = max(0, limit - used)
    return Dial(
        _percent(used, limit),
        "reserved" if limit else "disabled",
        unit,
        (
            Reading(
                "Reserved", f"{used:,}", PURPLE, min(1, used / limit) if limit else 0
            ),
            Reading("Left", f"{left:,}", MINT, left / limit if limit else 0),
            Reading("Limit", f"{limit:,}", BLUE),
        ),
    )


def budget_card(b: ImageUsageReport) -> Card:
    limits = b.budget
    section, note = _budget(b)
    return Card(
        "Image budget",
        "All servers  ·  Cloudflare neurons",
        _capacity(b.today, limits.daily, "Daily budget"),
        section,
        Section(
            "Daily allocation",
            (
                _quota("Members", b.today_manual, limits.manual, 2),
                _quota("Adventure", b.today_adventure, limits.adventure, 3),
            ),
            hint="Reserved",
        ),
        note,
    )


def member_card(used: int, limit: int) -> Card:
    left = max(0, limit - used)
    dial = Dial(
        str(left),
        "left today",
        "Image attempts",
        (
            Reading("Used", f"{used:,}", PURPLE, min(1, used / limit) if limit else 0),
            Reading("Left", f"{left:,}", MINT, left / limit if limit else 0),
            Reading("Daily limit", f"{limit:,}", BLUE),
        ),
    )
    return Card(
        "Your images",
        "Personal allowance  ·  All servers",
        dial,
        Section(
            "Daily allowance",
            (_quota("Attempts used", used, limit, 2),),
            hint=f"{used} of {limit}",
        ),
        Section("What counts", empty="Accepted attempts, even if they fail."),
        "Shared limits also apply" if limit else "Personal image requests disabled",
    )


def _images(r: Report) -> tuple[Dial, Section]:
    checks: Counter[str] = Counter()
    for label, n in r.attempts.items():
        if label.startswith(IMAGE_CHECKS):
            checks[label.rsplit(" · ", 1)[-1]] += n
    dial = _results(checks, "image checks")
    deliveries: Counter[str] = Counter()
    for label, n in r.images.items():
        if label.startswith("delivery · "):
            deliveries[label.rsplit(" · ", 1)[-1]] += n
    # Image admissions can predate the meter. Never infer failed posts from the difference.
    counts = {
        "Delivered": deliveries["ok"],
        "Delivery issues": deliveries.total() - deliveries["ok"],
    }
    if r.reservations is not None:
        counts = {"Accepted": int(r.reservations["images"]), **counts}
    return dial, _ranked("Image requests", Counter(counts), fixed=True)


def _details(r: Report, detail: str) -> tuple[Dial, Section, Section]:
    data = r.breakdowns.get(detail, Counter())

    def outcomes(items: Counter[str]) -> Section:
        return _ranked(
            "Outcomes", Counter({outcome_name(k): v for k, v in items.items()})
        )

    if detail.startswith("Feature · "):
        dial = _results(data, "actions")
        actions = Counter({_KINDS[k]: r.kinds[k] for k in _KINDS})
        return (
            dial,
            outcomes(data),
            _ranked("All activity", actions, fixed=True),
        )
    results: Counter[str] = Counter()
    tasks: Counter[str] = Counter()
    models: Counter[str] = Counter()
    for label, n in data.items():
        name, model, outcome = label.split(" · ")
        results[outcome] += n
        tasks[name] += n
        if model != detail.removeprefix("Provider · "):
            models[model] += n
    return (
        _results(results, "calls"),
        _ranked("Calls by task", tasks),
        _ranked("Models", models) if models else outcomes(results),
    )


def daily_card(report: Report, note: str) -> Card:
    return Card(
        "Daily report",
        f"All servers  ·  {report.start:%d %b %Y} UTC",
        _results(report.outcomes, "provider calls"),
        _trend(report, "actions"),
        _trend(report, "calls"),
        note,
    )


def report_card(r: Report, detail: str) -> Card:
    scope = "This server" if r.guild_only else "All servers"
    end = r.start + timedelta(days=r.days - 1)
    period = (
        f"{r.start:%d %b} – {end:%d %b}" if r.days > 1 else f"Today  ·  {end:%d %b}"
    )
    subtitle = f"{scope}  ·  {period} UTC"
    title = selection_label(detail)
    dial = _results(r.outcomes, "provider calls")
    note = "Text report has the full breakdown"
    if detail == "Overview":
        title = "SuperBot usage"
        n = r.activity.total()
        kinds = Counter({_KINDS[k]: r.kinds[k] for k in _KINDS})
        top = _ranked(f"{n:,} action{'' if n == 1 else 's'}", kinds, fixed=True)
        bottom, note = _budget(r.budget)
    elif detail == "Activity":
        dial = _results(r.activity, "actions")
        top = _trend(r, "actions")
        bottom = _ranked("Most used", r.features)
        note = f"{r.tasks.total():,} separate task results"
    elif detail == "Games & economy":
        dial = Dial(
            f"{r.economy.total():,}",
            "transactions",
            "Separate from actions",
            (
                Reading(
                    "Quiz results",
                    str(
                        sum(
                            n for name, n in r.games.items() if name.startswith("quiz.")
                        )
                    ),
                    BLUE,
                ),
                Reading(
                    "XP awards",
                    str(
                        sum(n for name, n in r.games.items() if name.startswith("xp."))
                    ),
                    MINT,
                ),
            ),
        )
        top = _ranked("Games", r.games)
        bottom = _ranked("Economy", r.economy)
        note = "One game can award XP to several players"
    elif detail == "Providers":
        top = _trend(r, "calls")
        bottom = _ranked("Calls by provider", r.providers)
        if r.text_calls:
            inp, out = (
                f"{r.tokens[k]:,}" if k in r.tokens else "—"
                for k in ("input_total", "output")
            )
            note = f"Reported tokens · {inp} in · {out} out"
    elif detail == "Images":
        dial, top = _images(r)
        bottom, note = _budget(r.budget)
    elif detail == "Meter health":
        dial = Dial(
            f"{r.lag}s",
            "write delay",
            "Since restart",
            (
                Reading("Queued", str(r.pending), BLUE),
                Reading("Unconfirmed", str(r.dropped), GOLD),
                Reading("Write errors", str(r.failures), RED),
            ),
        )
        top = (
            _trend(r, "rss")
            if not r.guild_only
            else Section("Worker samples", empty="Choose All servers for worker data.")
        )
        bottom = _trend(r, "busy") if not r.guild_only else _trend(r, "actions")
        note = ""
    else:
        dial, top, bottom = _details(r, detail)
        if not r.breakdowns.get(detail):
            note = "Try another period or scope"
    return Card(title, subtitle, dial, top, bottom, note)

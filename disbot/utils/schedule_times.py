"""When a rule on a schedule is due: local time in, UTC out.

Standard library only: no database, no Discord. ``trigger_config`` holds one of two
shapes (``trigger_kind`` says which)::

    scheduled_time  {"repeat": "daily" | "weekly" | "once", "time": "08:00",
                     "days": [0, 3],          # Monday is 0; weekly only
                     "date": "2026-12-31"}    # once only
    interval        {"interval_minutes": 360, "start_at": "2026-12-26T07:00:00+00:00"}

A local time is turned into UTC for each day anew, so 08:00 stays 08:00 when the clock
changes. A time that does not exist that day goes out an hour later on the clock; a time
that comes twice goes out the first time only. An interval counts real hours from a fixed
start, so it does not drift.

The words in the ``ValueError`` of ``parse_time`` and ``parse_date`` are for the person
who typed the text.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from typing import Any
from zoneinfo import ZoneInfo, available_timezones

#: How late a post may still go out. Shorter for a short interval, see :func:`grace`.
GRACE = timedelta(hours=1)

DAYS = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)
_MONTHS = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)

#: The places offered first. The rest is found by typing a city.
COMMON_ZONES = (
    "Europe/Amsterdam",
    "Europe/London",
    "Europe/Berlin",
    "Europe/Paris",
    "Europe/Madrid",
    "Europe/Warsaw",
    "Europe/Athens",
    "Europe/Istanbul",
    "Europe/Moscow",
    "America/New_York",
    "America/Chicago",
    "America/Denver",
    "America/Los_Angeles",
    "America/Toronto",
    "America/Sao_Paulo",
    "America/Mexico_City",
    "Asia/Dubai",
    "Asia/Kolkata",
    "Asia/Singapore",
    "Asia/Shanghai",
    "Asia/Tokyo",
    "Asia/Seoul",
    "Australia/Sydney",
    "UTC",
)
_AREAS = (
    "Africa/",
    "America/",
    "Antarctica/",
    "Arctic/",
    "Asia/",
    "Atlantic/",
    "Australia/",
    "Europe/",
    "Indian/",
    "Pacific/",
)


def zone(name: str) -> ZoneInfo:
    """The time zone called *name*; ``ValueError`` when there is none."""
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError, OSError, TypeError) as exc:
        raise ValueError(f"unknown time zone {name!r}") from exc


def parse_time(text: str) -> time:
    """The time somebody typed: 8:00, 08.00, 20:30, 8pm."""
    found = re.fullmatch(
        r"(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?",
        text.strip().lower(),
    )
    if found and (found[2] or found[3]):
        hour, minute = int(found[1]), int(found[2] or 0)
        if found[3]:
            hour = hour % 12 + (12 if found[3] == "pm" else 0) if 0 < hour < 13 else 99
        if hour < 24 and minute < 60:
            return time(hour, minute)
    raise ValueError("Write the time like 8:00 or 20:30.")


def parse_date(text: str) -> date:
    """The date somebody typed: 2026-12-31 or 31 Dec 2026.

    03/04/2026 is refused: it is March for one reader and April for the other.
    """
    typed = text.strip()
    try:
        if found := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", typed):
            return date(int(found[1]), int(found[2]), int(found[3]))
        if found := re.fullmatch(r"(\d{1,2})\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})", typed):
            month = _MONTHS.index(found[2][:3].title()) + 1
            return date(int(found[3]), month, int(found[1]))
    except ValueError:
        pass
    raise ValueError("Write the date like 31 Dec 2026.")


# ---------------------------------------------------------------------------
# The next moment
# ---------------------------------------------------------------------------


def _interval(config: Mapping[str, Any]) -> timedelta:
    minutes = config.get("interval_minutes")
    if isinstance(minutes, bool) or not isinstance(minutes, int) or minutes <= 0:
        raise ValueError("interval_minutes must be a whole number above 0")
    return timedelta(minutes=minutes)


def _start(config: Mapping[str, Any]) -> datetime:
    start = datetime.fromisoformat(str(config.get("start_at")))
    if start.tzinfo is None:
        raise ValueError("start_at must say its time zone")
    return start.astimezone(timezone.utc)


def _clock_time(config: Mapping[str, Any]) -> time:
    text = str(config.get("time"))
    if not re.fullmatch(r"\d{2}:\d{2}", text):
        raise ValueError("time must look like 08:00")
    return time.fromisoformat(text)


def _days(config: Mapping[str, Any]) -> tuple[int, ...]:
    """The days it goes out, Monday 0. Every day unless it is weekly."""
    repeat = config.get("repeat")
    if repeat == "daily":
        return tuple(range(7))
    days = config.get("days")
    if repeat != "weekly" or not isinstance(days, (list, tuple)) or not days:
        raise ValueError("repeat must be daily, once, or weekly with days")
    if any(isinstance(d, bool) or d not in range(7) for d in days):
        raise ValueError("days must be 0 (Monday) to 6 (Sunday)")
    return tuple(sorted(set(days)))


def problems(trigger_kind: str, config: Mapping[str, Any]) -> list[str]:
    """What is wrong with the config of a timed rule; empty when nothing is.

    An interval may lack its start: that is the moment it is switched on.
    """
    try:
        if trigger_kind == "interval":
            _interval(config)
            if config.get("start_at") is not None:
                _start(config)
        elif trigger_kind == "scheduled_time":
            _clock_time(config)
            if config.get("repeat") == "once":
                date.fromisoformat(str(config.get("date")))
            else:
                _days(config)
    except ValueError as exc:
        return [f"trigger_config: {exc}"]
    return []


def next_slot(
    trigger_kind: str,
    config: Mapping[str, Any],
    tz: str,
    after: datetime,
) -> datetime | None:
    """The first moment strictly after *after*, in UTC.

    ``None``: there is none, because it was once and is past, or because this kind of
    rule does not run on time. ``ValueError``: the config or the zone can not be read.
    """
    if trigger_kind == "interval":
        step, start = _interval(config), _start(config)
        if after < start:
            return start
        return start + step * ((after - start) // step + 1)
    if trigger_kind != "scheduled_time":
        return None
    place, at = zone(tz), _clock_time(config)

    def moment(day: date) -> datetime:
        return datetime.combine(day, at, tzinfo=place).astimezone(timezone.utc)

    if config.get("repeat") == "once":
        slot = moment(date.fromisoformat(str(config.get("date"))))
        return slot if slot > after else None
    days = _days(config)
    first = after.astimezone(place).date() - timedelta(days=1)
    for ahead in range(10):
        day = first + timedelta(days=ahead)
        if day.weekday() in days and (slot := moment(day)) > after:
            return slot
    return None


def upcoming(
    trigger_kind: str,
    config: Mapping[str, Any],
    tz: str,
    after: datetime,
    count: int = 3,
) -> list[datetime]:
    """The next *count* moments, fewer when there are no more."""
    found: list[datetime] = []
    while len(found) < count:
        slot = next_slot(trigger_kind, config, tz, found[-1] if found else after)
        if slot is None:
            break
        found.append(slot)
    return found


def grace(trigger_kind: str, config: Mapping[str, Any]) -> timedelta:
    """How late it may still go out: an hour, or half the interval if that is less."""
    if trigger_kind == "interval":
        return min(GRACE, _interval(config) / 2)
    return GRACE


def in_words(trigger_kind: str, config: Mapping[str, Any]) -> str:
    """Like: Every Monday and Thursday at 08:00. The zone is said elsewhere."""
    if trigger_kind == "interval":
        minutes = _interval(config) // timedelta(minutes=1)
        for size, unit in ((1440, "day"), (60, "hour"), (1, "minute")):
            if minutes % size == 0:
                many = minutes // size
                return f"Every {unit}" if many == 1 else f"Every {many} {unit}s"
    at = f"{_clock_time(config):%H:%M}"
    if config.get("repeat") == "once":
        day = date.fromisoformat(str(config.get("date")))
        return f"Once, on {day.day} {_MONTHS[day.month - 1]} {day.year} at {at}"
    names = [DAYS[d] for d in _days(config)]
    if len(names) == 7:
        return f"Every day at {at}"
    listed = " and ".join(filter(None, (", ".join(names[:-1]), names[-1])))
    return f"Every {listed} at {at}"


# ---------------------------------------------------------------------------
# Choosing a zone
# ---------------------------------------------------------------------------


def _city(name: str) -> str:
    return name.rsplit("/", 1)[-1].replace("_", " ")


@lru_cache(maxsize=1)
def _all_zones() -> tuple[str, ...]:
    return tuple(sorted(z for z in available_timezones() if z.startswith(_AREAS)))


def find_zones(text: str, now: datetime) -> list[tuple[str, str]]:
    """Up to 25 zones for a typed city, as (name, "Amsterdam, 19:35 now").

    Without a text: the common ones.
    """
    wanted = text.strip().lower().replace("_", " ")
    names: list[str] = list(COMMON_ZONES)
    if wanted:
        rest = [z for z in _all_zones() if z not in COMMON_ZONES]
        hits = [z for z in (*names, *rest) if wanted in z.lower().replace("_", " ")]
        names = sorted(hits, key=lambda z: not _city(z).lower().startswith(wanted))
    found: dict[str, tuple[str, str]] = {}
    for name in names:
        words = f"{_city(name)}, {now.astimezone(zone(name)):%H:%M} now"
        found.setdefault(words, (name, words))
    return list(found.values())[:25]


__all__ = [
    "COMMON_ZONES",
    "DAYS",
    "GRACE",
    "find_zones",
    "grace",
    "in_words",
    "next_slot",
    "parse_date",
    "parse_time",
    "problems",
    "upcoming",
    "zone",
]

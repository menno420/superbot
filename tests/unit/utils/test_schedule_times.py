"""When a post is due: local time in, UTC out."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from utils import schedule_times as st

AMS = "Europe/Amsterdam"
DAILY = {"repeat": "daily", "time": "08:00"}


def utc(*parts):
    return datetime(*parts, tzinfo=timezone.utc)


def test_daily_is_strictly_later():
    slot = st.next_slot("scheduled_time", DAILY, AMS, utc(2026, 12, 28, 6, 59))
    assert slot == utc(2026, 12, 28, 7)
    assert st.next_slot("scheduled_time", DAILY, AMS, slot) == utc(2026, 12, 29, 7)


def test_weekly():
    config = {"repeat": "weekly", "time": "08:00", "days": [0, 3]}
    # Friday 25 December: Monday, Thursday, Monday.
    slots = st.upcoming("scheduled_time", config, AMS, utc(2026, 12, 25, 12))
    assert [s.day for s in slots] == [28, 31, 4]


def test_weekly_on_one_day_from_that_moment_is_a_week_later():
    config = {"repeat": "weekly", "time": "08:00", "days": [0]}
    slot = st.next_slot("scheduled_time", config, AMS, utc(2026, 12, 28, 7))
    assert slot == utc(2027, 1, 4, 7)


def test_once_and_then_never():
    config = {"repeat": "once", "time": "20:00", "date": "2026-12-31"}
    slot = utc(2026, 12, 31, 19)
    assert st.upcoming("scheduled_time", config, AMS, utc(2026, 12, 1)) == [slot]
    assert st.next_slot("scheduled_time", config, AMS, slot) is None


@pytest.mark.parametrize(
    ("after", "hour"),
    [(utc(2027, 3, 27, 12), 6), (utc(2027, 10, 30, 12), 7)],
)
def test_eight_stays_eight_when_the_clock_changes(after, hour):
    assert st.next_slot("scheduled_time", DAILY, AMS, after).hour == hour


def test_a_time_that_does_not_exist_goes_out_an_hour_later_on_the_clock():
    config = {"repeat": "daily", "time": "02:30"}
    slot = st.next_slot("scheduled_time", config, AMS, utc(2027, 3, 27, 12))
    assert f"{slot.astimezone(st.zone(AMS)):%d %H:%M}" == "28 03:30"


def test_a_time_that_comes_twice_goes_out_once():
    config = {"repeat": "daily", "time": "02:30"}
    slots = st.upcoming("scheduled_time", config, AMS, utc(2027, 10, 30, 12), 2)
    assert slots == [utc(2027, 10, 31, 0, 30), utc(2027, 11, 1, 1, 30)]


def test_an_interval_does_not_drift_after_a_late_look():
    config = {"interval_minutes": 360, "start_at": "2026-12-26T07:00:00+00:00"}
    assert st.next_slot("interval", config, "UTC", utc(2026, 12, 1)).day == 26
    late = utc(2026, 12, 26, 13, 0, 29)
    assert st.next_slot("interval", config, "UTC", late) == utc(2026, 12, 26, 19)


def test_other_kinds_do_not_run_on_time():
    assert st.next_slot("manual", {}, "UTC", utc(2026, 1, 1)) is None


@pytest.mark.parametrize(
    ("kind", "config", "tz"),
    [
        ("scheduled_time", DAILY, "Mars/Base"),
        ("scheduled_time", DAILY, ""),
        ("scheduled_time", {"repeat": "daily"}, AMS),
        ("scheduled_time", {"repeat": "weekly", "time": "08:00"}, AMS),
        ("scheduled_time", {"repeat": "once", "time": "08:00", "date": "x"}, AMS),
        ("interval", {"interval_minutes": 60}, "UTC"),
        ("interval", {"interval_minutes": 0, "start_at": "2026-12-26"}, "UTC"),
    ],
)
def test_what_can_not_be_read_is_a_value_error(kind, config, tz):
    with pytest.raises(ValueError):  # noqa: PT011
        st.next_slot(kind, config, tz, utc(2026, 1, 1))


def test_how_late_it_may_be():
    hour = timedelta(hours=1)
    assert st.grace("scheduled_time", DAILY) == hour
    assert st.grace("interval", {"interval_minutes": 60}) == hour / 2
    assert st.grace("interval", {"interval_minutes": 720}) == hour


@pytest.mark.parametrize(
    ("typed", "read"),
    [
        ("8:00", "08:00"),
        ("08.00", "08:00"),
        ("20:30", "20:30"),
        ("8pm", "20:00"),
        ("12 AM", "00:00"),
        ("12:15 pm", "12:15"),
    ],
)
def test_typed_times(typed, read):
    assert f"{st.parse_time(typed):%H:%M}" == read


@pytest.mark.parametrize("typed", ["", "8", "24:00", "13pm", "0am", "8:60", "soon"])
def test_odd_times_are_refused_with_an_example(typed):
    with pytest.raises(ValueError, match="like 8:00"):
        st.parse_time(typed)


@pytest.mark.parametrize("typed", ["2026-12-31", "31 Dec 2026", "31 december 2026"])
def test_typed_dates(typed):
    assert st.parse_date(typed).isoformat() == "2026-12-31"


@pytest.mark.parametrize("typed", ["03/04/2026", "31 Feb 2026", "31 Foo 2026", "tomorrow"])
def test_odd_dates_are_refused_with_an_example(typed):
    with pytest.raises(ValueError, match="like 31 Dec 2026"):
        st.parse_date(typed)


@pytest.mark.parametrize(
    ("kind", "config", "words"),
    [
        ("scheduled_time", DAILY, "Every day at 08:00"),
        (
            "scheduled_time",
            {"repeat": "weekly", "time": "08:00", "days": [3, 0]},
            "Every Monday and Thursday at 08:00",
        ),
        (
            "scheduled_time",
            {"repeat": "weekly", "time": "08:00", "days": [0, 1, 2]},
            "Every Monday, Tuesday and Wednesday at 08:00",
        ),
        (
            "scheduled_time",
            {"repeat": "weekly", "time": "08:00", "days": [4]},
            "Every Friday at 08:00",
        ),
        (
            "scheduled_time",
            {"repeat": "once", "time": "20:00", "date": "2026-12-31"},
            "Once, on 31 Dec 2026 at 20:00",
        ),
        ("interval", {"interval_minutes": 60}, "Every hour"),
        ("interval", {"interval_minutes": 360}, "Every 6 hours"),
        ("interval", {"interval_minutes": 10080}, "Every 7 days"),
    ],
)
def test_in_words(kind, config, words):
    assert st.in_words(kind, config) == words


def test_every_offered_zone_opens_and_a_city_is_found():
    now = utc(2026, 12, 25, 18, 35)
    offered = st.find_zones("", now)
    assert len(offered) == 24
    assert offered[0] == (AMS, "Amsterdam, 19:35 now")
    assert st.find_zones("rotter", now) == []
    assert ("America/New_York", "New York, 13:35 now") in st.find_zones("new y", now)
    assert len(st.find_zones("a", now)) == 25
    for name in st._all_zones():
        st.zone(name)

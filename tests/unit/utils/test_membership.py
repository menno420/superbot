"""A member who joined while the worker was running can still use role menus.

Discord's join event and member lookup need not agree to the microsecond, so a
membership is matched within a second; a rejoin is still a new membership.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from utils.membership import same_membership

JOINED = datetime(2027, 1, 1, 18, 8, 0, 123456, tzinfo=timezone.utc)


def test_sub_second_drift_is_the_same_membership():
    for drift in (timedelta(microseconds=1), timedelta(milliseconds=900)):
        assert same_membership(JOINED, JOINED + drift)
        assert same_membership(JOINED + drift, JOINED)


def test_a_rejoin_is_a_new_membership():
    for gap in (timedelta(seconds=1), timedelta(minutes=2), timedelta(days=3)):
        assert not same_membership(JOINED, JOINED + gap)
        assert not same_membership(JOINED + gap, JOINED)


def test_a_missing_or_undated_time_never_matches_a_dated_one():
    assert same_membership(None, None)
    assert not same_membership(None, JOINED)
    assert not same_membership(JOINED, None)
    assert not same_membership(JOINED.replace(tzinfo=None), JOINED)


def test_zones_do_not_matter():
    local = JOINED.astimezone(timezone(timedelta(hours=1)))
    assert same_membership(local, JOINED)

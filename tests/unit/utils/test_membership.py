"""A member who joined while the worker was running can still use role menus.

Discord's join event and member lookup need not agree to the microsecond, so a
membership is matched within a second; a rejoin is still a new membership.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from utils import membership
from utils.membership import note_departure, same_membership

JOINED = datetime(2027, 1, 1, 18, 8, 0, 123456, tzinfo=timezone.utc)
WHO = (1, 5)


@pytest.fixture(autouse=True)
def _nobody_left():
    membership._departed.clear()
    yield
    membership._departed.clear()


def test_sub_second_drift_is_the_same_membership():
    for drift in (timedelta(microseconds=1), timedelta(milliseconds=900)):
        assert same_membership(JOINED, JOINED + drift, WHO)
        assert same_membership(JOINED + drift, JOINED, WHO)


def test_a_rejoin_is_a_new_membership():
    for gap in (timedelta(seconds=1), timedelta(minutes=2), timedelta(days=3)):
        assert not same_membership(JOINED, JOINED + gap, WHO)
        assert not same_membership(JOINED + gap, JOINED, WHO)


def test_a_missing_or_undated_time_never_matches_a_dated_one():
    assert same_membership(None, None, WHO)
    assert not same_membership(None, JOINED, WHO)
    assert not same_membership(JOINED, None, WHO)
    assert not same_membership(JOINED.replace(tzinfo=None), JOINED, WHO)


def test_zones_do_not_matter():
    local = JOINED.astimezone(timezone(timedelta(hours=1)))
    assert same_membership(local, JOINED, WHO)


def test_a_departure_beats_the_tolerance():
    rejoined = JOINED + timedelta(milliseconds=500)
    note_departure(*WHO, at=JOINED + timedelta(milliseconds=200))
    assert not same_membership(JOINED, rejoined, WHO)
    assert same_membership(rejoined, rejoined, WHO)
    assert same_membership(JOINED, rejoined, (1, 6))


def test_an_earlier_departure_does_not_break_the_current_membership():
    note_departure(*WHO, at=JOINED - timedelta(days=1))
    assert same_membership(JOINED, JOINED + timedelta(milliseconds=3), WHO)

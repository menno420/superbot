"""Bounded settings: the defaults are today's numbers, a mistake never raises them."""

import pytest

from core.runtime.ai import image_budget
from utils.db.ai_image_usage import Limits

NAMES = (
    "AI_IMAGE_DAILY_NEURONS", "AI_IMAGE_MANUAL_DAILY_NEURONS", "AI_IMAGE_ADVENTURE_DAILY_NEURONS",
    "AI_IMAGE_MONTHLY_NEURONS", "AI_IMAGE_MEMBER_DAILY_IMAGES", "AI_IMAGE_SERVER_SHARE_PERCENT",
)


@pytest.fixture(autouse=True)
def unset(monkeypatch):
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)


def test_defaults_are_the_numbers_from_before():
    budget = image_budget.current()
    assert budget.limits("manual") == Limits(2_790_000, 90_000, 60_000, 30_000, 10)
    assert budget.limits("adventure") == Limits(2_790_000, 90_000, 30_000, 15_000, 10)
    assert budget.refused == ()


def test_settings_change_the_limits_and_the_share_follows(monkeypatch):
    monkeypatch.setenv("AI_IMAGE_DAILY_NEURONS", "20000")
    monkeypatch.setenv("AI_IMAGE_MANUAL_DAILY_NEURONS", " 16000 ")
    monkeypatch.setenv("AI_IMAGE_MONTHLY_NEURONS", "400000")
    monkeypatch.setenv("AI_IMAGE_MEMBER_DAILY_IMAGES", "0")
    monkeypatch.setenv("AI_IMAGE_SERVER_SHARE_PERCENT", "25")
    budget = image_budget.current()
    assert budget.limits("manual") == Limits(4_000_000, 200_000, 160_000, 40_000, 0)
    assert budget.refused == ()


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("raw", ["lots", "-1", "1e9", "5.5", "9999999", "9" * 5000, "²"])
def test_a_wrong_value_keeps_the_default(monkeypatch, name, raw):
    normal = image_budget.current()
    monkeypatch.setenv(name, raw)
    budget = image_budget.current()
    assert budget.refused == (name,)
    assert budget.limits("manual") == normal.limits("manual")
    assert budget.limits("adventure") == normal.limits("adventure")

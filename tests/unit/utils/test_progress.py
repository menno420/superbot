import pytest

from core.runtime.component_registry import progress_bar
from utils.progress import bar, count_bar, percent
from utils.ux_patterns.states import State


def test_full_only_when_full_and_started_when_started():
    assert bar(999, 1000) == "▰" * 9 + "▱"
    assert bar(1000, 1000) == "▰" * 10
    assert bar(1, 1000) == "▰" + "▱" * 9
    assert bar(0, 1000) == "▱" * 10
    assert bar(5, 0) == "▱" * 10
    assert bar(-3, 10) == "▱" * 10


@pytest.mark.parametrize(
    ("now", "end", "text"),
    [(0, 9, "0%"), (1, 1000, "<1%"), (999, 1000, ">99%"), (9, 9, "100%"), (1, 2, "50%")],
)
def test_percent_never_rounds_to_an_end(now, end, text):
    assert percent(now, end) == text


def test_both_numbers_are_there():
    assert count_bar(3, 5) == "▰▰▰▱▱ 3 of 5"
    assert count_bar(1, 28) == "▰▱▱▱▱▱▱▱▱▱ 1 of 28"
    assert progress_bar(1, 2) == "█████░░░░░ 50%"


def test_signs_are_different_without_colour():
    signs = [state.sign for state in State]
    assert len(set(signs)) == len(signs)
    assert all(state.word for state in State)

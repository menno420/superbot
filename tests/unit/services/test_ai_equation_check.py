"""The AI's equations are worked out before the answer is posted.

2026-12-23: asked for complicated ways to write 140, SuperBot offered two that
are 4580 and 172.
"""

from __future__ import annotations

import time
from unittest.mock import AsyncMock

import pytest

from services import ai_equation_check
from services.ai_equation_check import checked, review

ANSWER_140 = """Here are some gloriously overcomplicated ways to get **140**:

**Factorial chaos:**
- `(5! + 20) = 140` (120 + 20)
- `(7! - 460) = 140` (5040 - 4900)

**Sum tricks:**
- `(Σ(n=1 to 16) n) + 36 = 140` (sum of 1-16 is 136)
- `(1 + 2 + 3 + ... + 16) + 4 = 140`

**Trig/logarithmic nonsense:**
- `(e^(ln(140))) = 140`
- `(140 × sin²(θ) + 140 × cos²(θ)) = 140`
- `(∫₀¹ 140 dx) = 140`
- `(⌊√19600.5⌋) = 140`"""


@pytest.mark.asyncio
async def test_wrong_list_items_are_left_out_without_a_second_model_call() -> None:
    ask_again = AsyncMock()
    result = await checked(ANSWER_140, "most complicated equation for 140", ask_again)
    ask_again.assert_not_awaited()
    left_out = [line for line in ANSWER_140.split("\n") if line not in result]
    assert len(left_out) == 2
    assert "7! - 460" in left_out[0]
    assert "+ 36" in left_out[1]


@pytest.mark.asyncio
async def test_wrong_sum_in_a_sentence_is_asked_again() -> None:
    ask_again = AsyncMock(return_value="17 × 23 = 391, so 391 apples.")
    result = await checked("17 × 23 = 401, so 401 apples.", "17 * 23?", ask_again)
    assert result == "17 × 23 = 391, so 391 apples."
    assert "17 × 23 = 391" in ask_again.await_args.args[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("second", ["", "17 × 23 = 401 apples."])
async def test_still_wrong_or_no_second_answer_is_corrected(second: str) -> None:
    ask_again = AsyncMock(return_value=second)
    result = await checked("17 × 23 = 401 apples.", "", ask_again)
    assert result == "17 × 23 = 391 apples."
    assert ask_again.await_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("second", "expected"),
    [
        ("- 5 + 5 = 10\n- 2 × 5 = 10\n- 9 + 1 = 11", "- 5 + 5 = 10\n- 2 × 5 = 10"),
        ("- 9 + 2 = 10", "- 5 + 5 = 10"),  # the second try is worse
    ],
)
async def test_a_mostly_wrong_list_is_asked_again(second: str, expected: str) -> None:
    ask_again = AsyncMock(return_value=second)
    first = "- 5 + 5 = 10\n- 3 × 5 = 10\n- 4! = 10"
    assert await checked(first, "", ask_again) == expected
    ask_again.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_fault_never_costs_the_answer(monkeypatch) -> None:
    monkeypatch.setattr(ai_equation_check, "review", lambda *_: 1 / 0)
    assert await checked("2 + 2 = 5", "", AsyncMock()) == "2 + 2 = 5"
    monkeypatch.undo()
    ask_again = AsyncMock(side_effect=RuntimeError)
    assert await checked("2 + 2 = 5", "", ask_again) == "2 + 2 = 5"


@pytest.mark.parametrize(
    ("text", "fixed"),
    [
        ("That's **17 × 23 = 401**!", "That's **17 × 23 = 391**!"),
        ("Result: 6 x 7 = 41", "Result: 6 x 7 = 42"),
        ("1. √16 = 5", "1. √16 = 4"),
        ("$5 × 3 = $20", "$5 × 3 = $15"),
        ("1,000 + 1 = 1,002", "1,000 + 1 = 1,001"),
        ("10 / 4 = 3.5", "10 / 4 = 2.5"),
        ("10 / 3 = 4.5", "10 / 3 ≈ 3.33"),
        ("5 + 3 = 9, 2 + 2 = 4", "5 + 3 = 8, 2 + 2 = 4"),
        ("2 + 2 = 4 = 5", "2 + 2 = 4 ≠ 5"),
        # From real model answers, 2026-12-23.
        (r"\( 5! + 120 = 145 \)", " 5! + 120 = 240 "),
        (r"\( \sqrt{14400} + 1 = 145 \)", " √(14400) + 1 = 121 "),
        (r"\[ \frac{10}{4} = 3 \times 2 \]", " ((10)/(4)) ≠ 3 × 2 "),
        ("2 + 2 = 10; `3 + 3 = 10`", "2 + 2 = 4; `3 + 3 = 6`"),
        ("4 = 2 + 3 = 5", "4 ≠ 2 + 3 = 5"),
        ("`3! = 5!`", "`3! ≠ 5!`"),
        ("1 + 2 + 3 + ... + 16 = 140", "1 + 2 + 3 + ... + 16 = 136"),
        ("(7! - 460) = 140 (5040 - 4900)", "(7! - 460) = 4580 (5040 - 4900)"),
        ("9 + 9 = 19 (nine twice)", "9 + 9 = 18 (nine twice)"),
        ("Total = €500 + €15 = €520", "Total = €500 + €15 = €515"),
        ("Tip: 87.50 + 13.13 = 101.00", "Tip: 87.50 + 13.13 = 100.63"),
    ],
)
def test_wrong_equations_are_corrected(text: str, fixed: str) -> None:
    assert ai_equation_check._repair(text, "") == fixed


@pytest.mark.parametrize(
    "text",
    [
        # Right, or right as people write it.
        "(5! + 20) = 140 (120 + 20)",
        "2 + 2 = 4!",
        "10 / 3 = 3.33",
        "10 / 3 = 3",
        "50 * 20 = 1,000",
        "50 × 20 = 1.000",
        "5 + 3 = 8. 2 + 2 = 4",
        r"\[ 7! = 7 \times 6 \times 5 \times 4 \times 3 \times 2 \times 1 = 5040 \]",
        r"\( \log_{2}(2^{145}) = 145 \)",
        r"\( 100.63 \div 4 = 25.1575 \)",
        "Interest = €530.45 * 0.03 = €15.91",
        "Each = 100 / 7 = 14.29",
        "2 * 3 = 2 (1 + 2)",
        "2 * 3 = 2 (1 + 7)",
        r"\[ - 2 + 1 = -1 \]",
        "- 2 + 1 = -1",
        "3!! = 3",
        "Powers of two: `1 + 2 + ... + 128 = 255`.",
        "1 + 2 + … + 128 = 255",
        # Not a sum, or only a part of one.
        r"7! = 7 \foo 6",
        r"c^2 = 3^{2} + 4^{2}",
        "9 >= 3 + 4 = 8",
        "3x + 2 = 8",
        "y - 2 = 8",
        "HP = 200",
        "2 * (a + 3) = 10",
        "f(2+1) = 10",
        "half of 10 + 2 = 7",
        "3 apples + 2 = 6",
        "5 + 3 = 9 times 2",
        "2+2=4k",
        "999! = 0.5",
        "T5 + 1 = 9",
        "x ** 2 + 1 = 8",
        "9 >= 3 + 4",
        "https://x.y/?a=5+3",
        "<@&5>=3",
        # Said to be wrong, or true in another way.
        "that is not 5 + 3 = 9",
        "5 != 3",
        "10 + 10 = 100 in binary",
        "20% - 5 = 15",
        "log(100) = 4.6",
        "sin(90) = 2",
        "6/2(1+2) = 1",
        "```\n2 + 2 = 5\n```",
    ],
)
def test_anything_doubtful_is_left_alone(text: str) -> None:
    assert review(text).wrong == []


def test_the_members_own_equation_is_a_quote() -> None:
    assert review("You wrote 7! - 460 = 140: off!", "is 7!-460=140 right?").wrong == []


def test_the_members_latex_is_a_quote_too() -> None:
    question = r"Is \frac{1}{2} + 1 = 9 correct?"
    assert review(r"You wrote `\frac{1}{2} + 1 = 9`. No!", question).wrong == []


def test_a_long_answer_is_checked_quickly() -> None:
    for text in ("1.1," * 500 + "= 5", "(" * 900 + "=" * 900, "2 + 2 = 5, " * 180):
        start = time.monotonic()
        review(text)
        assert time.monotonic() - start < 1.0

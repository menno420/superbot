"""Maths the way people write it, in a counting channel.

Owner report 2026-12-23: ChatGPT's and SuperBot's own "complicated ways to
write 140" were rejected; only plain ``+ - * /`` counted.
"""

from __future__ import annotations

import re
import time

import pytest

from cogs.counting.handler import _decide_random
from utils.written_maths.parsing import parse_message
from cogs.counting.rules import build_rules_embed


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # The equations from the report.
        ("(5! + 3⁴ − √81) / 2 + log₂(64) + √1089 = 135", 135),
        ("(12² - 4) = 140", 140),
        ("(√19600) = 140", 140),
        ("(1 + 2 + 3 + ... + 16) + 4 = 140", 140),
        ("(Σ(n=1 to 16) n) + 4 = 140", 140),
        ("(e^(ln(140))) = 140", 140),
        ("(140 × sin²(θ) + 140 × cos²(θ)) = 140", 140),
        ("(∫₀¹ 140 dx) = 140", 140),
        ("(⌊√19600.5⌋) = 140", 140),
        # Variants of the same notation.
        ("∑ₙ₌₁¹⁶ n", 136),
        ("∑_{n=1}^{16} n²", 1496),
        ("∏(n=1 to 5) n", 120),
        ("∫(0 to π) sin(x) dx", 2),
        ("∫(0 to 9) √x dx", 18),
        ("2 + 4 + … + 10", 30),
        ("1 + 2 + ... + 16 + 4", 140),
        ("log2(64)", 6),
        ("log₂64", 6),
        ("log(125, 5)", 3),
        ("∛27", 3),
        ("⌈19.5⌉", 20),
        ("2⁻¹ × 280", 140),
        ("280 ÷ 2", 140),
        ("7 ✖️ 20", 140),
        ("2(3 + 4)", 14),
        ("floor(2π)", 6),
        ("`135`", 135),
        ("1,000", 1000),
        ("ten divided by two", 5),
        ("two to the power of five", 32),
        ("five squared", 25),
    ],
)
def test_written_maths_counts(text: str, expected: int) -> None:
    assert parse_message(text) == expected


def test_every_example_in_the_rules_counts() -> None:
    text = " ".join(field.value or "" for field in build_rules_embed().fields)
    examples = [e for e in re.findall(r"`([^`]+)`", text) if e != "="]
    assert len(examples) >= 10
    assert {example: parse_message(example) for example in examples} == dict.fromkeys(
        examples,
        21,
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("5^2 + 1", 26),  # was 5^(2 + 1)
        ("2^3^2", 512),
        ("-2^2", -4),
        ("e^ln(140)", 140),  # was 139: rounding dust was cut off
        ("7 / 2", 3),  # a real fraction is still cut off
        ("floor(10^12 + 3/4) - 10^12 + 21", 21),  # a real fraction, not dust
        ("ceil(10^12 + 1/4) - 10^12 + 20", 21),
        ("10^12 + 3/4", 10**12),
        ("floor((0.7 + 0.1) * 10)", 8),  # 7.999999999999999 is dust
        ("e^ln(10^12)", 10**12),
        ("twenty 5", 25),  # was 205
        ("XIV-IV", 10),  # was 14 + 4
        ("twenty-one", 21),
        ("100 25", 125),
    ],
)
def test_value_is_right(text: str, expected: int) -> None:
    assert parse_message(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        # SuperBot suggested these two for 140; they are 4580 and 172.
        "(7! - 460) = 140",
        "(Σ(n=1 to 16) n) + 36 = 140",
        "θ",  # could be anything
        "θ + 1",
        "θ - α",
        "θ = θ",
        "sign(θ) + 20",  # one value for θ > 0, another for θ < 0
        "floor(θ / 100) + 21",
        "⌊θ / 1000000⌋ + 21",
        "√(θ²) / θ + 20",
        "10^12 + 0.5 = 10^12",
        "∫(0 to 1) 1/x dx",  # infinite
        "∫(0 to 1) 100 * cos(64 * pi * x) dx",  # too fast to add up
        "1 + 2 + 4 + ... + 16",  # not evenly spaced
        "16 + 15 + ... + 20",
        "Σ(n=5 to 1) n",
        "n + 1",
        "∫₀¹ 140",
        "20...",
        "1.2.3",
        "(-8)^(1/2)",
        "comb(2.5, 1)",
        "5 / 0",
        "½",
    ],
)
def test_meaningless_or_wrong_is_rejected(text: str) -> None:
    assert parse_message(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "((9^1000)^1000)^1000",
        "comb(999999999, 99999999)",
        "perm(999999999, 999999)",
        "round(5, -999999999)",
        "∏(n=1 to 1000) 1000!",
        "Σ(n=1 to 1000) Σ(k=1 to 1000) n * k",
        "Σ(n=1 to 999999999) n",
        "(" * 190 + "1" + ")" * 190,
        "√" * 390 + "1",
        "-" * 390 + "1",
        "one" * 1300,
    ],
)
def test_costly_messages_are_refused_quickly(text: str) -> None:
    start = time.monotonic()
    assert parse_message(text) is None
    assert time.monotonic() - start < 1.0


def test_huge_guess_fits_in_a_discord_message() -> None:
    data = {"next_expected": 30, "range_lo": 1, "range_hi": 90, "current_count": 0}
    parsed = parse_message("999!")
    assert parsed is not None
    reply = _decide_random(data, parsed, "1").reply
    assert reply is not None
    assert len(reply) < 200

"""The randomizer: what it understands, its limits, and that it is fair."""

from __future__ import annotations

import random
from collections import Counter

import pytest

from utils import dice


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", dice.Dice()),
        ("20", dice.Dice(high=20)),
        ("d20", dice.Dice(high=20)),
        ("2D6+3", dice.Dice(count=2, bonus=3)),
        ("2 d6 - 1", dice.Dice(count=2, bonus=-1)),
        ("10-20", dice.Dice(10, 20)),
        ("10 to 20", dice.Dice(10, 20)),
        ("-5..5", dice.Dice(-5, 5)),
        ("d20 best", dice.Dice(high=20, count=2, keep="best")),
        ("disadvantage 3d20", dice.Dice(high=20, count=3, keep="worst")),
    ],
)
def test_reads_what_people_type(text, expected):
    assert dice.parse(text) == expected


@pytest.mark.parametrize(
    "text",
    ["hello", "0d6", "26d6", "d1", "20-10", "d1000001", "d6+9999999", "9" * 5000, "d²"],
)
def test_says_no_in_words(text):
    with pytest.raises(dice.DiceError):
        dice.parse(text)


def test_every_number_comes_up_equally_often():
    rolled = Counter(
        dice.roll(dice.Dice(10, 20), random.Random(n)).total for n in range(22_000)
    )
    assert set(rolled) == set(range(10, 21))
    assert all(1_800 < n < 2_200 for n in rolled.values()), rolled


def test_best_worst_and_bonus():
    rng = random.Random(1)
    for _ in range(200):
        best = dice.roll(dice.parse("d20 best"), rng)
        assert best.total == max(best.faces) and len(best.faces) == 2
        worst = dice.roll(dice.parse("3d20 worst"), rng)
        assert worst.total == min(worst.faces) and len(worst.faces) == 3
        plus = dice.roll(dice.parse("2d6+3"), rng)
        assert plus.total == sum(plus.faces) + 3
        assert str(plus.total) in plus.line


def test_options_and_teams():
    assert dice.split_options("pizza, soup or, salad") == ["pizza", "soup or", "salad"]
    assert dice.split_options("tea or iced coffee") == ["tea", "iced coffee"]
    assert dice.split_options("a b c") == ["a", "b", "c"]
    chosen, line = dice.pick(["a", "b"])
    assert chosen in "ab" and chosen in line
    made, _ = dice.teams(list("abcdefg"), 3)
    assert sorted(map(len, made)) == [2, 2, 3]
    assert sorted(sum(made, [])) == list("abcdefg")
    with pytest.raises(dice.DiceError):
        dice.teams(["a", "b"], 3)
    with pytest.raises(dice.DiceError):
        dice.pick(["only"])


@pytest.mark.parametrize(
    ("text", "asks"),
    [
        ("roll a d20 for me", True),
        ("Please roll ten d20 dice", True),
        ("flip a coin", True),
        ("give me a random number between 1 and 9", True),
        ("gooi een dobbelsteen", True),
        ("I attack the troll, let the dice decide", True),
        ("pick one of us at random", True),
        ("how do I roll a d20?", False),
        ("what are the odds when I roll two dice", False),
        ("who runs this server?", False),
    ],
)
def test_knows_when_somebody_asks_for_chance(text, asks):
    assert dice.asks_for_chance(text) is asks

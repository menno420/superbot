"""Every variation of Rock Paper Scissors is fair, and every result can be told."""

from __future__ import annotations

import pytest

from utils.rps_rules import (
    EMOJI,
    MOVE_ALIASES,
    VARIATIONS,
    determine_winner,
    find_variation,
    normalize_move,
    rules_text,
    tell,
    variation,
)

ALL = list(VARIATIONS.values())


@pytest.mark.parametrize("v", ALL, ids=lambda v: v.key)
def test_every_choice_beats_half_of_the_others(v):
    half = (len(v.moves) - 1) / 2
    assert {m: len(v.beats[m]) for m in v.moves} == dict.fromkeys(v.moves, half)
    for one in v.moves:
        for two in v.moves:
            if one != two:
                assert (two in v.beats[one]) != (one in v.beats[two]), (one, two)
                assert determine_winner(one, two, v.key) in (1, 2)
                assert tell(one, two, v.key) == tell(two, one, v.key)
        assert determine_winner(one, one, v.key) == 0


def test_every_step_of_the_ladder_adds_two():
    sizes = [len(v.moves) for v in ALL if set(v.moves) >= {"rock", "paper"}]
    assert sizes == [3, 5, 7, 9, 11, 13, 15]


@pytest.mark.parametrize("v", ALL, ids=lambda v: v.key)
def test_it_fits_on_a_screen(v):
    assert len(v.moves) <= 20  # four rows; the last row is for Back
    assert len(rules_text(v.key)) <= 4096
    assert len(v.title) <= 100 and len(v.about) <= 100
    assert all(m in EMOJI for m in v.moves)


def test_what_somebody_types_is_one_choice():
    for v in ALL:
        for move in v.moves:
            for text in (move, move.upper(), EMOJI[move], *MOVE_ALIASES.get(move, ())):
                assert normalize_move(f" {text} ", v.key) == move
    assert normalize_move("lizard", "classic") is None


@pytest.mark.parametrize(
    ("text", "key"),
    [
        ("classic", "classic"),
        ("lizard_spock", "lizard_spock"),
        ("Lizard & Spock", "lizard_spock"),
        ("spock", "lizard_spock"),
        ("15", "dragons"),
        ("dragon", "dragons"),
        ("ghost", "spirits"),
        ("robot", "robots"),
        ("elements", "elements"),
        ("elemental", "elemental"),
        ("human & robot", "robots"),
    ],
)
def test_a_variation_is_found_by_what_people_say(text, key):
    assert find_variation(text).key == key


def test_an_unknown_variation():
    assert find_variation("banana") is None
    assert find_variation(" ") is None
    assert variation("gone").key == "classic"

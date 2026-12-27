"""Pig Latin: the rule, and what it leaves alone so that people still understand it."""

from __future__ import annotations

import pytest

from utils.piglatin import pig_word, piglatin_scored

# ruff: noqa: S101


@pytest.mark.parametrize(
    ("word", "said"),
    [
        ("hello", "ellohay"),
        ("Hello", "Ellohay"),
        ("HELLO", "ELLOHAY"),
        ("apple", "appleway"),
        ("quick", "ickquay"),
        ("square", "aresquay"),
        ("my", "ymay"),
        ("yellow", "ellowyay"),
        ("string", "ingstray"),
        ("that's", "at'sthay"),
        ("I'm", "I'mway"),
        ("école", "écoleway"),
        ("I", "Iway"),
        # No vowel, another alphabet, a brand: as they are.
        ("hmm", "hmm"),
        ("привет", "привет"),
        ("iPhone", "iPhone"),
        ("don’t", "don’t"),
        ("never", "never"),
        ("d'accord", "d'accord"),
    ],
)
def test_one_word(word, said):
    assert pig_word(word) == said


@pytest.mark.parametrize(
    ("strength", "said"),
    [
        ("light", "I antway to see Anna in 5 minutes, not aterlay"),
        ("standard", "I antway otay eesay Anna inway 5 minutes, not aterlay"),
        ("strong", "Iway antway otay eesay Anna inway 5 minutes, not aterlay"),
    ],
)
def test_the_strengths(strength, said):
    text = "I want to see Anna in 5 minutes, not later"
    assert piglatin_scored(text, strength)[0] == said


def test_the_example_from_the_picture():
    text = "Hello everyone, who wants to play tonight?"
    said = "Ellohay everyoneway, owhay antsway otay ayplay onighttay?"
    assert piglatin_scored(text) == (said, 7)


def test_sad_news_stays_as_typed():
    text = "my grandma died last night"
    assert piglatin_scored(text) == (text, 0)


def test_a_long_message_that_no_longer_fits_stays_whole():
    text = "hello " * 330
    assert piglatin_scored(text) == (text, 0)

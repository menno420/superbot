"""One matcher per list: the same answers as word by word, and fast for a long list."""

from __future__ import annotations

import random
import re

import pytest

from utils import text_obfuscation as words_mod
from utils.text_obfuscation import compile_word_pattern, count_occurrences, matcher_for

# ruff: noqa: S101, S311


@pytest.mark.parametrize(
    ("content", "words", "found"),
    [
        ("have a good day", ["god"], None),
        ("oh gooood", ["god"], "god"),
        ("STRASSE", ["strasse"], "strasse"),
        ("\u0130STANBUL is big", ["istanbul"], "istanbul"),
        ("a 5 5", ["ass"], "ass"),
        ("what the fuuucker", ["fuck*"], "fuck*"),
        ("bad and god", ["god", "bad"], "god"),  # the order of the list
        ("anything at all", ["*", " ", ""], None),
        ("", ["bad"], None),
    ],
)
def test_find(content, words, found):
    assert matcher_for(words).find(content, strict=True) == found


def test_without_strict_only_the_word_as_typed():
    matcher = matcher_for(["badword"])
    assert matcher.find("such a BADWORDS") == "badword"
    assert matcher.find("such a b.a.d.w.o.r.d") is None


@pytest.mark.parametrize("content", ["\u200b", "\u3164", "\u200b\u3164\u2800"])
def test_only_invisible_characters_is_zero(content):
    """BUG-0040: nothing is left to read, which raised instead of counting zero."""
    assert count_occurrences(content, ["bad"]) == 0
    assert matcher_for(["bad"]).find(content, strict=True) is None


@pytest.mark.parametrize(
    "entry",
    ["bad\uff0a", "bad*\u200b", "bad\uff0a\u3164", "bad\u200b*", "\uff42\uff41\uff44*"],
)
@pytest.mark.parametrize("text", ["bad", "badly", "b4dly", "a badge", "abad", "ba", "x"])
def test_a_disguised_star_is_a_star(entry, text):
    """BUG-0041: strict matching and counting read the entry as ``bad*``."""
    hit = matcher_for(["bad*"]).find(text, strict=True) is not None
    assert (matcher_for([entry]).find(text, strict=True) == entry) is hit
    assert count_occurrences(text, [entry]) == count_occurrences(text, ["bad*"])


def test_a_disguised_star_changes_nothing_without_strict_or_without_a_star():
    assert matcher_for(["bad\uff0a"]).find("badly") is None
    assert matcher_for(["bad\u200b"]).find("badly", strict=True) is None
    assert matcher_for(["\uff0a", "*\u200b"]).find("hello", strict=True) is None


def test_the_quick_look_never_hides_a_word():
    """Random messages: the same answer as trying every pattern on every message."""
    rng = random.Random(3)
    for _ in range(1500):
        words = ["".join(rng.choices("abdos", k=rng.randint(1, 4))) for _ in range(4)]
        text = "".join(rng.choices("aabdoosABDOS .'", k=rng.randint(1, 25)))
        slow = next((w for w in words if compile_word_pattern(w).search(text)), None)
        assert matcher_for(words).find(text) == slow


def test_a_list_of_a_thousand_words_only_tries_the_few_that_can_match(monkeypatch):
    """Word by word this took 0.3 seconds a message, and the whole bot waits for it."""
    rng = random.Random(1)
    words = ["".join(rng.choices("bcdfghjklm", k=8)) for _ in range(1000)] + ["event"]
    tried = []
    real = words_mod._cached_pattern

    def counted(word: str, elongation: bool) -> re.Pattern[str]:
        tried.append(word)
        return real(word, elongation)

    monkeypatch.setattr(words_mod, "_cached_pattern", counted)
    text = "shall we all meet a few minutes before the event starts tonight?"
    assert matcher_for(words).find(text, strict=True) == "event"
    assert count_occurrences(text, words) == 1
    assert set(tried) == {"event"}

"""Tests for the obfuscation-resistant word matcher (utils.text_obfuscation).

The pure module carries the bulk of the feature's value, so it is tested
exhaustively here: every evasion class it is meant to defeat, the
false-positive boundaries it must NOT cross (Scunthorpe-safety), and the
invisible-character layer specifically.
"""

from __future__ import annotations

import pytest

from utils.text_obfuscation import (
    compile_word_pattern,
    deobfuscate,
    find_obfuscated_match,
)

WORDS = ["bad", "spam", "ass"]


# ---------------------------------------------------------------------------
# deobfuscate — normalization primitives
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("bad", "bad"),
        ("BAD", "bad"),
        ("ＢＡＤ", "bad"),  # fullwidth
        ("𝐛𝐚𝐝", "bad"),  # mathematical bold
        ("ｂａｄ", "bad"),  # fullwidth lower
        ("bád", "bad"),  # precomposed accent
        ("bád", "bad"),  # combining accent (zalgo-style)
        ("b4d", "bad"),  # leet inside a letter-token
        ("a$$", "ass"),  # leet symbols inside a letter-token
        ("455", "455"),  # bare number — NOT folded to a word
        ("2026", "2026"),  # year stays a year
    ],
)
def test_deobfuscate(raw: str, expected: str) -> None:
    assert deobfuscate(raw) == expected


def test_deobfuscate_strips_zero_width() -> None:
    assert deobfuscate("b​a​d") == "bad"


def test_deobfuscate_strips_invisible_letters() -> None:
    # Hangul filler (Lo) + braille blank (So) — invisible but NOT format chars.
    assert deobfuscate("bㅤa⠀d") == "bad"


# ---------------------------------------------------------------------------
# find_obfuscated_match — catches (the point of the feature)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "content",
    [
        "bad",  # plain
        "BAD",  # caps
        "b4d",  # leet
        "b a d",  # spaced
        "b.a.d",  # dot-separated
        "b-a-d",  # dash-separated
        "b_a_d",  # underscore-separated
        "ＢＡＤ",  # fullwidth
        "𝐛𝐚𝐝",  # mathematical
        "this is b4d stuff",  # embedded
        "a 5 5",  # spaced leet (combined evasion)
    ],
)
def test_match_catches_obfuscation(content: str) -> None:
    assert find_obfuscated_match(content, WORDS) is not None


@pytest.mark.parametrize(
    "sep",
    [
        "​",  # zero width space
        "‌",  # zero width non-joiner
        "‍",  # zero width joiner
        "⁠",  # word joiner
        "﻿",  # BOM / zero width no-break space
        "ㅤ",  # HANGUL FILLER (the "passes advanced bots" one)
        "ᅟ",  # HANGUL CHOSEONG FILLER
        "⠀",  # BRAILLE PATTERN BLANK
        "ﾠ",  # HALFWIDTH HANGUL FILLER
        "­",  # SOFT HYPHEN
    ],
)
def test_match_catches_invisible_insertion(sep: str) -> None:
    """A banned word broken up by invisible characters is still caught."""
    payload = sep.join("bad")  # b<inv>a<inv>d
    assert find_obfuscated_match(payload, WORDS) == "bad"


def test_match_catches_unicode_confusables() -> None:
    # Cyrillic а (U+0430), Greek о would not apply; build "bad" from look-alikes.
    assert find_obfuscated_match("bаd", WORDS) == "bad"  # Cyrillic a


def test_match_returns_original_word() -> None:
    # The configured term is returned (for the audit reason), not its
    # normalized form.
    assert find_obfuscated_match("SP4M!!", ["spam"]) == "spam"


# ---------------------------------------------------------------------------
# find_obfuscated_match — false-positive boundaries (must NOT match)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "content",
    [
        "hello world",  # unrelated
        "therapist",  # contains "rapist" — must NOT trip a banned "rapist"
        "class",  # contains "ass"
        "grass",  # contains "ass"
        "455",  # bare number — must NOT become "ass"
        "the bassist played",  # "bassist" contains "ass"
    ],
)
def test_match_avoids_false_positives(content: str) -> None:
    assert find_obfuscated_match(content, ["bad", "ass", "rapist"]) is None


def test_therapist_not_flagged_as_rapist() -> None:
    # The headline Scunthorpe case: separator collapse never crosses a real
    # word boundary, so normal prose with no spacing is safe.
    assert find_obfuscated_match("my therapist is great", ["rapist"]) is None


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("content", "words"),
    [
        ("", ["bad"]),
        ("anything", []),
        ("anything", [""]),
    ],
)
def test_match_edge_cases_return_none(content: str, words: list[str]) -> None:
    assert find_obfuscated_match(content, words) is None


def test_deobfuscate_empty() -> None:
    assert deobfuscate("") == ""


# ---------------------------------------------------------------------------
# compile_word_pattern — inflections + elongation (2026-12-17 live report:
# a banned "tiktok" let "Tiktoks" through, and "tiiiktok"-style stretching)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Tiktok",
        "TIKTOK",
        "Tiktoks",
        "tiktok's",
        "tiktok’s",
    ],
)
def test_word_pattern_catches_inflections(text):
    assert compile_word_pattern("tiktok").search(f"lol {text} now")


@pytest.mark.parametrize("text", ["Toktik", "Teektok", "mytiktok", "tiktokification"])
def test_word_pattern_keeps_word_boundaries(text):
    assert not compile_word_pattern("tiktok").search(text)


def test_word_pattern_does_not_cross_into_unrelated_prefix():
    assert not compile_word_pattern("rapist").search("my therapist said")


def test_elongation_only_in_strict_pattern():
    assert compile_word_pattern("tiktok", elongation=True).search("tiiiktooook")
    assert not compile_word_pattern("tiktok").search("tiiiktooook")


@pytest.mark.parametrize(
    "text", ["Tikt0ks", "t i k t o k s", "tiiiktok", "ＴＩＫＴＯＫＳ"]
)
def test_strict_match_catches_combined_evasion(text):
    assert find_obfuscated_match(text, ["tiktok"]) == "tiktok"


@pytest.mark.parametrize(
    ("word", "text"),
    [
        ("spic", "spicy food"),
        ("spic", "add spices to taste"),
        ("spic", "spicing it up"),
        ("cum", "add cumin"),
        ("tiktok", "tiktoker"),
    ],
)
def test_word_pattern_skips_suffixes_that_form_real_words(word, text):
    assert not compile_word_pattern(word).search(text)


@pytest.mark.parametrize("text", ["fuck", "fucking", "FUCKER", "fuckers", "fucked"])
def test_stem_marker_matches_longer_forms(text):
    assert compile_word_pattern("fuck*").search(f"oh {text} no")
    assert find_obfuscated_match(f"oh {text} no", ["fuck*"]) == "fuck*"


def test_stem_marker_keeps_leading_boundary():
    assert not compile_word_pattern("fuck*").search("motherfuck")  # prefix, not tail


def test_elongation_does_not_turn_real_words_into_hits():
    assert find_obfuscated_match("have a good day", ["god"]) is None
    assert find_obfuscated_match("gooood", ["god"]) == "god"


def test_elongation_has_no_catastrophic_backtracking():
    import time

    start = time.perf_counter()
    assert find_obfuscated_match("x" * 2000 + "a", ["xxx", "tiktok"]) is None
    assert time.perf_counter() - start < 0.5


@pytest.mark.parametrize(
    "text",
    [
        "such b a d ones",  # it was glued to its neighbours: "suchbadones"
        "such a b a d",
        "am i b a d a lot",
        "such b.a.d",
        "such b 4 d",
        "such b_a_d",
    ],
)
def test_a_spaced_out_word_is_found_next_to_other_words(text):
    assert find_obfuscated_match(text, ["bad"]) == "bad"


def test_letters_glued_to_the_word_before_are_still_found():
    assert find_obfuscated_match("fu c k", ["fuck"]) == "fuck"


@pytest.mark.parametrize(
    ("text", "word"),
    [
        ("we have c l a s s today", "ass"),
        ("the rapist", "therapist"),
        ("a b c d e", "bad"),
        ("plan b and a dog", "bad"),
        ("1 2 3 4", "bad"),
    ],
)
def test_a_spaced_out_word_is_not_found_inside_another(text, word):
    assert find_obfuscated_match(text, [word]) is None

"""Pig Latin: "hello" becomes "ellohay", by a rule and not from a table of words.

The consonants in front move to the end and get "ay"; a word that starts with a vowel
gets "way". Links, code, mentions and anything with a digit stay as written: see
:mod:`utils.speech_engine`. And because nearly every word changes here:

* a "no" stays readable: "not", "never", "don't" and the like are left alone;
* a name in the middle of a sentence and the word behind a number stay;
* sad news stays as typed.

Light only changes words of four letters or more, Standard all but single letters,
Strong those too.
"""

from __future__ import annotations

import functools
import random
import re
import unicodedata

from utils.speech_engine import (
    DEFAULT_STRENGTH,
    LIGHT,
    STANDARD,
    STRONG,
    is_serious,
    rewrite_protected,
)

_WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*")
_KEEP = frozenset({"no", "not", "never", "nope", "cannot", "none", "nothing", "nor"})
_SHORTEST = {LIGHT: 4, STANDARD: 2, STRONG: 1}


def _starts_with_vowel(text: str) -> bool:
    """Whether the first letter is a vowel, with or without an accent."""
    return unicodedata.normalize("NFD", text)[:1] in tuple("aeiou")


def pig_word(word: str) -> str:
    """One word in Pig Latin; a word without a vowel ("hmm") comes back as it is."""
    lower = word.lower()
    if lower in _KEEP or re.search(r"n['’]t$", lower):
        return word
    if word[1:] != lower[1:] and not word.isupper():
        return word  # iPhone, McDonald: not an ordinary word
    if _starts_with_vowel(lower):
        new = f"{lower}way"
    else:
        cut = 1
        while cut < len(lower):
            if lower[cut] == "u" and lower[cut - 1] == "q":
                cut += 1  # "quick" → "ickquay"
                continue
            if lower[cut] == "y" or _starts_with_vowel(lower[cut]):
                break
            cut += 1
        if cut >= len(lower) or not lower[:cut].isalpha():
            return word
        new = f"{lower[cut:]}{lower[:cut]}ay"
    if word.isupper() and len(word) > 1:
        return new.upper()
    return new[:1].upper() + new[1:] if word[:1].isupper() else new


def _prose(
    segment: str, rng: random.Random, before: str, *, shortest: int
) -> tuple[str, int]:
    del rng  # a rule, no dice
    changes = 0

    def say(match: re.Match[str]) -> str:
        nonlocal changes
        word = match.group(0)
        ahead = (before + segment[: match.start()]).rstrip(' *_~|"“(')
        starts = not ahead or ahead[-1] in ".!?…\n:"
        named = word[:1].isupper() and not word.isupper() and not starts
        if len(word) < shortest or ahead[-1:].isdigit():
            return word
        if named and not re.match(r"I['’]", word):
            return word
        new = pig_word(word)
        changes += new != word
        return new

    return _WORD.sub(say, segment), changes


def piglatin_scored(
    text: str,
    strength: str = DEFAULT_STRENGTH,
    *,
    rng: random.Random | None = None,
) -> tuple[str, int]:
    """Rewrite ``text`` in Pig Latin; return ``(rewritten, change_score)``."""
    if is_serious(text):
        return text, 0
    shortest = _SHORTEST.get(strength, _SHORTEST[DEFAULT_STRENGTH])
    return rewrite_protected(
        text, functools.partial(_prose, shortest=shortest), rng=rng
    )


__all__ = ["pig_word", "piglatin_scored"]

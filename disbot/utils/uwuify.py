"""UwU: soft and silly, and still easy to read.

Light swaps a few words, Standard also softens r and l where the word stays
readable, and Strong is the original uwu speak (every ``r``/``l`` → ``w``,
``n`` + vowel → ``ny``, stutters and faces). Links, code, mentions and the rest
stay as written: see :mod:`utils.speech_engine`.
"""

from __future__ import annotations

import random
import re

from utils.speech_engine import (
    DEFAULT_STRENGTH,
    STRONG,
    Voice,
    is_serious,
    rewrite_protected,
    speak,
)

FACES: tuple[str, ...] = (
    "(・ω・)",
    "( • ω´ • )",
    "owo",
    "UwU",
    ">w<",
    "^w^",
    "(ᵘﻌᵘ)",
    "OwO",
    "uwu",
    ":3",
    "x3",
    "(⁄ ⁄•⁄ω⁄•⁄ ⁄)",
)

_WORD_START = re.compile(r"(?<![\w'])([A-Za-z])(?=[A-Za-z]{2})")
_SENTENCE_END = re.compile(r"([.!?,])(\s+)")

STUTTER_CHANCE = 0.08
FACE_AT_PUNCTUATION_CHANCE = 0.25
FACE_AT_END_CHANCE = 0.5


def _letters(segment: str) -> tuple[str, int]:
    """Apply the letter rules to plain prose; return (text, substitutions)."""
    changes = 0

    def sub(pattern: str, repl: str, s: str) -> str:
        nonlocal changes
        s, n = re.subn(pattern, repl, s)
        changes += n
        return s

    segment = sub(r"(?:r|l)", "w", segment)
    segment = sub(r"(?:R|L)", "W", segment)
    segment = sub(r"n([aeiou])", r"ny\1", segment)
    segment = sub(r"N([aeiou])", r"Ny\1", segment)
    segment = sub(r"N([AEIOU])", r"NY\1", segment)
    segment = sub(r"ove\b", "uv", segment)
    return segment, changes


def _decorate(segment: str, rng: random.Random) -> tuple[str, int]:
    """Add stutters and mid-text faces; return (text, decoration score)."""
    score = 0

    def stutter(match: re.Match[str]) -> str:
        nonlocal score
        if rng.random() < STUTTER_CHANCE:
            score += 2
            return f"{match.group(1)}-{match.group(1)}"
        return match.group(1)

    segment = _WORD_START.sub(stutter, segment)

    def face(match: re.Match[str]) -> str:
        nonlocal score
        if rng.random() < FACE_AT_PUNCTUATION_CHANCE:
            score += 3
            return f"{match.group(1)} {rng.choice(FACES)}{match.group(2)}"
        return match.group(0)

    segment = _SENTENCE_END.sub(face, segment)
    return segment, score


def _uwu_prose(segment: str, rng: random.Random, before: str) -> tuple[str, int]:
    del before
    prose, n = _letters(segment)
    prose, d = _decorate(prose, rng)
    return prose, n + d


def _uwu_finish(text: str, score: int, rng: random.Random) -> tuple[str, int]:
    # A closing face only on messages that already read as uwu prose.
    if score and not is_serious(text) and rng.random() < FACE_AT_END_CHANCE:
        return f"{text.rstrip()} {rng.choice(FACES)}", score + 3
    return text, score


# --- readable uwu (Light and Standard) ---------------------------------------

# Changing r/l here would make another real word, or blur a number or a side.
_KEEP = frozenset(
    [
        "right",
        "left",
        "light",
        "late",
        "later",
        "rate",
        "read",
        "lead",
        "red",
        "led",
        "road",
        "load",
        "rock",
        "lock",
        "row",
        "low",
        "rip",
        "lip",
        "run",
        "ran",
        "rent",
        "lent",
        "ride",
        "lied",
        "royal",
        "loyal",
        "lose",
        "loose",
        "rose",
        "three",
        "four",
        "eleven",
        "twelve",
        "hundred",
        "thousand",
        "million",
        "zero",
        "real",
        "reel",
        "role",
        "roll",
        "rule",
        "lice",
        "rice",
        "lies",
        "lay",
        "ray",
    ],
)
# r or l becomes w in front of a sounded vowel; "there" and "people" stay.
_SOFT = re.compile(r"(?:r{1,2}|l{1,2})(?=[aiouy]|e(?!\b))", re.IGNORECASE)


def _soft_word(word: str) -> str:
    if word.lower() in _KEEP or word.isupper():
        return word

    def w(match: re.Match[str]) -> str:
        found = match.group(0)
        return ("W" if found[0].isupper() else "w") + ("w" if len(found) > 1 else "")

    return _SOFT.sub(w, word)


UWU = Voice(
    replies={
        "ok": ("okie", "okie dokie"),
        "okay": ("okie", "okie dokie"),
        "yes": ("yesh", "yus"),
        "yeah": "yesh",
        "yep": "yesh",
        "no": ("nuu", "nopies"),
        "nope": "nopies",
        "why": ("but why", "whyyy"),
        "what": "whaaat",
        "nice": "so nicey",
        "hi": ("haii", "hewwo"),
        "hello": "hewwo",
        "hey": "heyy",
        "thanks": ("thankies", "thank you so much"),
        "thank you": "thankies",
        "bye": "bye byeee",
        "good night": "nini, sweet dweams",
        "sorry": "sowwy",
    },
    light={
        "hi": "haii",
        "hello": "hewwo",
        "^yes": "yesh",
        "^yeah": "yesh",
        "^no": "nuu",
        "please": "pwease",
        "pls": "pwease",
        "sorry": "sowwy",
        "thanks": "thankies",
        "love": "wuv",
        "loves": "wuvs",
        "friend": "fwend",
        "friends": "fwends",
        "cute": "kyute",
        "small": "smol",
        "little": "wittle",
        "wow": "waaa",
        "omg": "omigosh",
        "good night": "nini",
        "good morning": "good mownin",
        "let's go": "let's gooo",
        "lets go": "lets gooo",
    },
    standard={
        "wait for me,": "wait for meee,",
        "cat": "kitty",
        "dog": "doggo",
        "food": "nommies",
        "eating": "nomming",
        "hug": "huggie",
        "sleepy": "eepy",
        "sad": "sadge",
        "happy": "happi",
        "what's this": "what's dis",
        "good job": "good jobbies",
        "congratulations": "yayyy, congwats",
        "congrats": "yayyy, congwats",
        "very": "vewy",
        "this": "dis",
    },
    closers=("uwu", "owo", "(・ω・)", "^w^", ">w<", ":3"),
    closers_after_question=True,
    word=_soft_word,
)


def uwuify_scored(
    text: str,
    strength: str = DEFAULT_STRENGTH,
    *,
    rng: random.Random | None = None,
) -> tuple[str, int]:
    """Rewrite ``text`` in uwu style; return ``(rewritten, change_score)``.

    Strong is the original uwu speak, letter for letter; Light and Standard stay
    easy to read. ``change_score`` is 0 exactly when nothing changed.
    """
    if strength == STRONG:
        return rewrite_protected(text, _uwu_prose, finish=_uwu_finish, rng=rng)
    return speak(text, UWU, strength, rng=rng)


__all__ = ["FACES", "UWU", "uwuify_scored"]

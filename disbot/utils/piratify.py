"""Pirate speech for the uwulock subsystem — pure, stdlib-only.

``piratify(text)`` rewrites prose the way a storybook pirate talks ("ahoy",
"ye", "me hearties", dropped g's, the odd "Arrr!") and leaves links, code,
mentions, emoji and timestamps untouched — the protected-span handling, the
crc32-seeded randomness and the 2000-character rule are shared with
:mod:`utils.uwuify` (:func:`utils.uwuify.rewrite_protected`).
"""

from __future__ import annotations

import random
import re

from utils.uwuify import rewrite_protected, swap_words

# Whole-word swaps (case is kept: "Hello" → "Ahoy", "YOU" → "YE").
WORDS: dict[str, str] = {
    "hello": "ahoy",
    "hi": "ahoy",
    "hey": "ahoy",
    "yes": "aye",
    "yeah": "aye",
    "yep": "aye",
    "no": "nay",
    "nope": "nay",
    "my": "me",
    "you": "ye",
    "your": "yer",
    "you're": "ye be",
    "youre": "ye be",
    "is": "be",
    "are": "be",
    "am": "be",
    "the": "th'",
    "of": "o'",
    "and": "an'",
    "for": "fer",
    "friend": "matey",
    "friends": "hearties",
    "buddy": "matey",
    "dude": "matey",
    "guys": "me hearties",
    "everyone": "all hands",
    "money": "doubloons",
    "cash": "doubloons",
    "coins": "pieces o' eight",
    "stop": "avast",
    "wait": "avast",
    "wow": "blimey",
    "omg": "shiver me timbers",
    "lol": "har har",
    "lmao": "yo ho ho",
    "food": "grub",
    "drink": "grog",
    "boss": "cap'n",
    "captain": "cap'n",
    "bathroom": "head",
    "toilet": "head",
    "left": "port",
    "right": "starboard",
    "house": "ship",
    "home": "ship",
    "steal": "plunder",
    "stole": "plundered",
    "treasure": "booty",
    "cool": "shipshape",
    "awesome": "shipshape",
    "nice": "fine as a fair wind",
    "idiot": "bilge rat",
    "kid": "cabin boy",
    "talk": "parley",
}

# Dropped g: "sailing" → "sailin'" (3+ letters before -ing, so "king"/"sing" stay).
_ING = re.compile(r"\b([A-Za-z]{3,})ing\b")

TAGS: tuple[str, ...] = (
    "Arrr!",
    "Yo ho ho!",
    "Shiver me timbers!",
    "Arrr, matey!",
    "Savvy?",
    "Yarrr!",
)
TAG_CHANCE = 0.5


def _prose(segment: str, rng: random.Random) -> tuple[str, int]:
    segment, changes = swap_words(segment, WORDS)
    segment, n = _ING.subn(r"\1in'", segment)
    return segment, changes + n


def _finish(text: str, score: int, rng: random.Random) -> tuple[str, int]:
    if score and rng.random() < TAG_CHANCE:
        return f"{text.rstrip()} {rng.choice(TAGS)}", score + 3
    return text, score


def piratify_scored(text: str, *, rng: random.Random | None = None) -> tuple[str, int]:
    """Rewrite ``text`` as pirate speech; return ``(rewritten, change_score)``."""
    return rewrite_protected(text, _prose, finish=_finish, rng=rng)


def piratify(text: str, *, rng: random.Random | None = None) -> str:
    return piratify_scored(text, rng=rng)[0]


__all__ = ["piratify", "piratify_scored"]

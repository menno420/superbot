"""Gangster speech for the uwulock subsystem — pure, stdlib-only.

``gangsterify(text)`` rewrites prose in the 1930s movie-mobster register
("see?", "the big cheese", "dough", "coppers", "capisce?"): stock film slang,
written in plain spelling. It deliberately does **not** imitate any real
accent or dialect (no respelled pronunciation) — the joke is the slang, not
a group of people. Links, code, mentions, emoji and timestamps are left
untouched; the protected-span handling, the crc32-seeded randomness and the
2000-character rule are shared with :mod:`utils.uwuify`.
"""

from __future__ import annotations

import random
import re

from utils.uwuify import rewrite_protected, swap_words

WORDS: dict[str, str] = {
    "hello": "hey",
    "hi": "hey",
    "yes": "yeah",
    "money": "dough",
    "cash": "dough",
    "dollars": "clams",
    "coins": "clams",
    "police": "the coppers",
    "cops": "coppers",
    "cop": "copper",
    "friend": "pal",
    "friends": "pals",
    "buddy": "pal",
    "dude": "pal",
    "guys": "fellas",
    "everyone": "the whole gang",
    "boss": "big cheese",
    "leader": "big cheese",
    "admin": "boss",
    "admins": "bosses",
    "mods": "the muscle",
    "jail": "the big house",
    "prison": "the big house",
    "snitch": "rat",
    "snitched": "ratted",
    "leave": "scram",
    "trouble": "a jam",
    "problem": "a jam",
    "car": "set of wheels",
    "idiot": "wise guy",
    "nothing": "nothin'",
    "something": "somethin'",
    "nice": "swell",
    "cool": "swell",
    "great": "swell",
    "awesome": "the bee's knees",
    "thanks": "much obliged",
    "lol": "heh, see",
    "steal": "pinch",
    "stole": "pinched",
}

_ING = re.compile(r"\b([A-Za-z]{3,})ing\b")

TAGS: tuple[str, ...] = (
    "See?",
    "Nyeah, see?",
    "Capisce?",
    "Get it, wise guy?",
    "And that's the way it is, see.",
    "Ya hear me?",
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


def gangsterify_scored(
    text: str, *, rng: random.Random | None = None
) -> tuple[str, int]:
    """Rewrite ``text`` in movie-mobster slang; return ``(rewritten, score)``."""
    return rewrite_protected(text, _prose, finish=_finish, rng=rng)


def gangsterify(text: str, *, rng: random.Random | None = None) -> str:
    return gangsterify_scored(text, rng=rng)[0]


__all__ = ["gangsterify", "gangsterify_scored"]

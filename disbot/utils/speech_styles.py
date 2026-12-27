"""Speech styles for the uwulock subsystem — the one registry of styles.

A lock rewrites a member's messages in one **style**. A style is a table of words
next to this module, spoken by :mod:`utils.speech_engine`, which keeps links,
code, mentions, names, numbers and negations as written:

* ``uwu``      : :mod:`utils.uwuify` (the default);
* ``pirate``   : :mod:`utils.piratify`, a playful storybook crew;
* ``gangster`` : :mod:`utils.gangsterify`, a 1930s caper film in plain spelling,
  never an imitation of a real accent or dialect;
* ``piglatin`` : :mod:`utils.piglatin`, by a rule instead of a table of words.

Add a style by writing its words and one :class:`SpeechStyle` entry here;
the setting's choices, the slash option and the relay all read this table.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from utils.gangsterify import gangsterify_scored
from utils.piglatin import piglatin_scored
from utils.piratify import piratify_scored
from utils.speech_engine import DEFAULT_STRENGTH
from utils.uwuify import uwuify_scored


@dataclass(frozen=True)
class SpeechStyle:
    key: str
    label: str  # "UwU", "Pirate" — option and settings labels
    emoji: str
    speak: str  # "uwu speak" — "reposts them in <speak>"
    locked: str  # "pirate-locked" — "<member> was <locked> for 10 minutes"
    rewrite: Callable[..., tuple[str, int]]


DEFAULT_STYLE = "uwu"

STYLES: dict[str, SpeechStyle] = {
    "uwu": SpeechStyle("uwu", "UwU", "🥺", "uwu speak", "UwU-locked", uwuify_scored),
    "pirate": SpeechStyle(
        "pirate",
        "Pirate",
        "🏴\u200d☠️",
        "pirate speak",
        "pirate-locked",
        piratify_scored,
    ),
    "gangster": SpeechStyle(
        "gangster",
        "Gangster",
        "🕶️",
        "gangster slang",
        "gangster-locked",
        gangsterify_scored,
    ),
    "piglatin": SpeechStyle(
        "piglatin",
        "Pig Latin",
        "🐷",
        "Pig Latin",
        "Pig Latin-locked",
        piglatin_scored,
    ),
}

STYLE_KEYS: tuple[str, ...] = tuple(STYLES)


def get_style(key: str | None) -> SpeechStyle:
    """The style for ``key``; an unknown or missing key reads as uwu.

    Lenient on purpose: a lock row written by v1 (no style) or a style that
    was later removed keeps working as uwu instead of breaking the relay.
    """
    return STYLES.get((key or "").strip().lower(), STYLES[DEFAULT_STYLE])


def find_style(typed: str) -> str | None:
    """The style key a person means by ``typed``, or ``None``."""
    word = typed.strip().lower()
    return next((k for k, s in STYLES.items() if word in (k, s.label.lower())), None)


def rewrite_scored(
    style: str | None,
    text: str,
    strength: str = DEFAULT_STRENGTH,
) -> tuple[str, int]:
    """Rewrite ``text`` in ``style``; return ``(rewritten, change_score)``."""
    return get_style(style).rewrite(text, strength)


__all__ = [
    "DEFAULT_STYLE",
    "STYLES",
    "STYLE_KEYS",
    "SpeechStyle",
    "find_style",
    "get_style",
    "rewrite_scored",
]

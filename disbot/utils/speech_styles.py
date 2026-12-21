"""Speech styles for the uwulock subsystem — the one registry of styles.

A lock rewrites a member's messages in one **style**. Each style is a pure,
stdlib-only rewriter next to this module, and all of them share
:func:`utils.uwuify.rewrite_protected` (links, code, mentions, emoji and
timestamps stay byte-for-byte; crc32-seeded randomness; a rewrite over 2000
characters leaves the message as written):

* ``uwu``      — :mod:`utils.uwuify` (the v1 style and the default);
* ``pirate``   — :mod:`utils.piratify`;
* ``gangster`` — :mod:`utils.gangsterify` (1930s movie-mobster slang, plain
  spelling — never an imitation of a real accent or dialect).

Add a style by writing its rewriter and one :class:`SpeechStyle` entry here;
the setting's choices, the slash option and the relay all read this table.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from utils.gangsterify import gangsterify_scored
from utils.piratify import piratify_scored
from utils.uwuify import uwuify_scored


@dataclass(frozen=True)
class SpeechStyle:
    key: str
    label: str  # "UwU", "Pirate" — option and settings labels
    emoji: str
    speak: str  # "uwu speak" — "reposts them in <speak>"
    locked: str  # "uwulocked" — "<member> was <locked> for 10 minutes"
    rewrite: Callable[..., tuple[str, int]]


DEFAULT_STYLE = "uwu"

STYLES: dict[str, SpeechStyle] = {
    "uwu": SpeechStyle("uwu", "UwU", "🥺", "uwu speak", "uwulocked", uwuify_scored),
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
}

STYLE_KEYS: tuple[str, ...] = tuple(STYLES)


def get_style(key: str | None) -> SpeechStyle:
    """The style for ``key``; an unknown or missing key reads as uwu.

    Lenient on purpose: a lock row written by v1 (no style) or a style that
    was later removed keeps working as uwu instead of breaking the relay.
    """
    return STYLES.get((key or "").strip().lower(), STYLES[DEFAULT_STYLE])


def rewrite_scored(style: str | None, text: str) -> tuple[str, int]:
    """Rewrite ``text`` in ``style``; return ``(rewritten, change_score)``."""
    return get_style(style).rewrite(text)


__all__ = [
    "DEFAULT_STYLE",
    "STYLES",
    "STYLE_KEYS",
    "SpeechStyle",
    "get_style",
    "rewrite_scored",
]

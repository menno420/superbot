"""UwU text transform for the uwulock subsystem — pure, stdlib-only.

``uwuify(text)`` rewrites prose in the familiar uwu style (``r``/``l`` →
``w``, ``n`` + vowel → ``ny`` + vowel, the odd stutter and kaomoji face)
while leaving the parts of a Discord message that must stay intact
byte-for-byte untouched:

* links (``https://…``) — rewriting a URL breaks it;
* code spans and code blocks (```` ``` ```` / `` ` ``);
* Discord markup: user / role / channel mentions, custom emoji,
  timestamps (``<@123>``, ``<:name:id>``, ``<t:…>``);
* ``:shortcode:`` emoji.

Randomness (stutters, faces) is drawn from a :class:`random.Random` seeded
from the text itself unless the caller passes one, so the same message
always rewrites the same way — deterministic in tests, and a repeated
message looks repeated.

The function also returns a *change score* — how much the rewrite changed
the message — which the subsystem uses to pick a lock's "most unhinged
line" for the end-of-lock recap.
"""

from __future__ import annotations

import functools
import random
import re
import zlib
from collections.abc import Callable

# Discord's hard limit for a message body.
MAX_MESSAGE_LEN = 2000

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

# Spans that must survive verbatim, matched in this order of precedence.
_PROTECTED = re.compile(
    r"```.*?```"  # code block
    r"|`[^`\n]+`"  # inline code
    r"|<a?:\w+:\d+>"  # custom emoji
    r"|<(?:@[!&]?|#)\d+>"  # user / role / channel mention
    r"|<t:\d+(?::[tTdDfFR])?>"  # timestamp
    r"|<?https?://\S+>?"  # link (optionally <suppressed>)
    r"|:\w+:"  # :shortcode: emoji
    r"|@(?:everyone|here)\b",  # mass pings (never pinged; keep them readable)
    re.DOTALL,
)

_WORD_START = re.compile(r"(?<![\w'])([A-Za-z])(?=[A-Za-z]{2})")
_SENTENCE_END = re.compile(r"([.!?,])(\s+)")

STUTTER_CHANCE = 0.08
FACE_AT_PUNCTUATION_CHANCE = 0.25
FACE_AT_END_CHANCE = 0.5


def _seeded_rng(text: str) -> random.Random:
    return random.Random(zlib.crc32(text.encode("utf-8")))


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


Transform = Callable[[str, random.Random], tuple[str, int]]
Finish = Callable[[str, int, random.Random], tuple[str, int]]


def rewrite_protected(
    text: str,
    transform: Transform,
    *,
    finish: Finish | None = None,
    rng: random.Random | None = None,
) -> tuple[str, int]:
    """Apply a speech style to the prose of ``text``; return ``(text, score)``.

    The shared skeleton of every uwulock style (uwu, pirate, gangster):
    ``transform`` rewrites each run of plain prose between the protected
    spans (links, code, mentions, emoji, timestamps — :data:`_PROTECTED`),
    which are kept byte-for-byte; ``finish`` may then decorate the whole
    message (a closing face or catchphrase). Randomness comes from a
    :class:`random.Random` seeded from the text (crc32) unless one is passed,
    so the same message always rewrites the same way.

    The score is 0 exactly when nothing changed. A rewrite longer than
    :data:`MAX_MESSAGE_LEN` is not truncated: the original comes back with
    score 0, so the relay leaves it alone instead of losing its tail.
    """
    if not text or not text.strip():
        return text, 0
    rng = rng or _seeded_rng(text)

    parts: list[str] = []
    score = 0
    pos = 0
    for match in _PROTECTED.finditer(text):
        if match.start() > pos:
            prose, n = transform(text[pos : match.start()], rng)
            parts.append(prose)
            score += n
        parts.append(match.group(0))
        pos = match.end()
    if pos < len(text):
        prose, n = transform(text[pos:], rng)
        parts.append(prose)
        score += n

    out = "".join(parts)
    if finish is not None:
        out, score = finish(out, score, rng)
    if len(out) > MAX_MESSAGE_LEN:
        return text, 0
    return out, score


def _match_case(src: str, repl: str) -> str:
    if src.isupper() and len(src) > 1:
        return repl.upper()
    if src[:1].isupper():
        return repl[:1].upper() + repl[1:]
    return repl


def swap_words(segment: str, table: dict[str, str]) -> tuple[str, int]:
    """Replace whole words from ``table`` (keys lower-case), keeping case.

    ``"Hello"`` → ``"Ahoy"``, ``"YOU"`` → ``"YE"``. Apostrophes count as part of
    a word, so ``"you're"`` is one key. Returns ``(text, swaps)``.
    """
    if not table:
        return segment, 0
    pattern = _swap_pattern(tuple(sorted(table, key=len, reverse=True)))
    count = 0

    def repl(match: re.Match[str]) -> str:
        nonlocal count
        word = match.group(0)
        new = table.get(word.lower())
        if new is None:
            return word
        count += 1
        return _match_case(word, new)

    return pattern.sub(repl, segment), count


@functools.lru_cache(maxsize=16)
def _swap_pattern(keys: tuple[str, ...]) -> re.Pattern[str]:
    alternation = "|".join(re.escape(k) for k in keys)
    return re.compile(rf"(?<![\w'])(?:{alternation})(?![\w'])", re.IGNORECASE)


def _uwu_prose(segment: str, rng: random.Random) -> tuple[str, int]:
    prose, n = _letters(segment)
    prose, d = _decorate(prose, rng)
    return prose, n + d


def _uwu_finish(text: str, score: int, rng: random.Random) -> tuple[str, int]:
    # A closing face only on messages that already read as uwu prose.
    if score and rng.random() < FACE_AT_END_CHANCE:
        return f"{text.rstrip()} {rng.choice(FACES)}", score + 3
    return text, score


def uwuify_scored(text: str, *, rng: random.Random | None = None) -> tuple[str, int]:
    """Rewrite ``text`` in uwu style; return ``(rewritten, change_score)``.

    ``change_score`` is 0 exactly when nothing changed. A rewrite that would
    exceed :data:`MAX_MESSAGE_LEN` (rewriting can grow a message) is not
    truncated — the original is returned unchanged with score 0, so the relay
    leaves it alone instead of losing its tail.
    """
    return rewrite_protected(text, _uwu_prose, finish=_uwu_finish, rng=rng)


def uwuify(text: str, *, rng: random.Random | None = None) -> str:
    """Rewrite ``text`` in uwu style (see :func:`uwuify_scored`)."""
    return uwuify_scored(text, rng=rng)[0]


__all__ = [
    "FACES",
    "MAX_MESSAGE_LEN",
    "rewrite_protected",
    "swap_words",
    "uwuify",
    "uwuify_scored",
]

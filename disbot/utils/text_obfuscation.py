r"""Obfuscation-resistant text matching for the prohibited-words filter.

Pure, stdlib-only, no Discord I/O — so it is exhaustively unit-testable and can
be shared by the cog, a service, or a future API surface (``utils/`` may import
stdlib only).

The problem
-----------
A naive word filter compiles ``re.compile(rf"\\b{word}\\b", IGNORECASE)`` and
matches it against the raw message.  Every mainstream bot (Sapphire, Carl, MEE6,
Dyno) does exactly this, and it is trivially evaded:

* **leetspeak** — ``b4d``, ``a$$``, ``f@ck``
* **unicode confusables** — ``bаd`` (Cyrillic а), ``fμ¢k`` (Greek mu, cent sign)
* **compatibility glyphs** — ``ｂａｄ`` (fullwidth), ``𝐛𝐚𝐝`` (mathematical bold)
* **separator insertion** — ``b a d``, ``b.a.d``, ``b-a-d``
* **invisible-character insertion** — a zero-width space / joiner *between* the
  letters so the word reads normally to a human but no substring matches.

The invisible-character class is the interesting one.  A bot that strips "all
format characters" (Unicode category ``Cf``) catches ``U+200B`` ZERO WIDTH SPACE
and friends — but **misses** the characters that render blank yet are *not*
format characters: HANGUL FILLER ``U+3164`` and the choseong/jungseong fillers
(category ``Lo`` — *letters*), the BRAILLE PATTERN BLANK ``U+2800`` (``So`` — a
*symbol*), HALFWIDTH HANGUL FILLER ``U+FFA0``.  Those slip past category-based
strippers, which is exactly how "passes some advanced bots but not all" works.
We defend with **both** layers: strip the ``Cf``/``Mn``/``Me`` categories *and*
an explicit set of the invisible-but-not-format characters.

The approach
------------
:func:`deobfuscate` normalizes a string to *what a human actually reads* — fold
compatibility glyphs, drop invisibles and combining marks, map confusables, fold
leetspeak (only inside tokens that contain a letter, so a bare number like
``455`` is never turned into ``ass``).  Matching then happens with word
boundaries preserved, so normal prose keeps a low false-positive rate — notably
``therapist`` never matches a banned ``rapist`` because no separator collapse
crosses a real word.  :func:`find_obfuscated_match` returns the first banned word
a message trips, or ``None``.
"""

from __future__ import annotations

import dataclasses
import functools
import re
import unicodedata
from collections.abc import Iterable, Iterator, Sequence

# ---------------------------------------------------------------------------
# Invisible / zero-width / combining handling
# ---------------------------------------------------------------------------

# Unicode general categories that are always safe to strip: combining marks
# (accents, zalgo stacks) and format characters (zero-width space/joiner, the
# invisible Unicode tag block U+E0000-E007F, most variation selectors).
_STRIP_CATEGORIES = frozenset({"Mn", "Me", "Cf"})

# Characters that render invisible/blank but are NOT in the categories above —
# a category-only stripper misses these, so we list them explicitly.  This is
# the layer that catches the "passes advanced bots" evasion.
_INVISIBLE = frozenset(
    {
        0x00AD,  # SOFT HYPHEN
        0x115F,  # HANGUL CHOSEONG FILLER          (Lo — a "letter")
        0x1160,  # HANGUL JUNGSEONG FILLER         (Lo)
        0x17B4,  # KHMER VOWEL INHERENT AQ
        0x17B5,  # KHMER VOWEL INHERENT AA
        0x180E,  # MONGOLIAN VOWEL SEPARATOR
        0x200B,  # ZERO WIDTH SPACE
        0x200C,  # ZERO WIDTH NON-JOINER
        0x200D,  # ZERO WIDTH JOINER
        0x2060,  # WORD JOINER
        0x2061,  # FUNCTION APPLICATION  (invisible)
        0x2062,  # INVISIBLE TIMES
        0x2063,  # INVISIBLE SEPARATOR
        0x2064,  # INVISIBLE PLUS
        0x2800,  # BRAILLE PATTERN BLANK            (So — a "symbol")
        0x3164,  # HANGUL FILLER                    (Lo)
        0xFEFF,  # ZERO WIDTH NO-BREAK SPACE / BOM
        0xFFA0,  # HALFWIDTH HANGUL FILLER          (Lo)
    },
)

# Exotic spaces normalized to a plain ASCII space so they read as ordinary
# separators (handled by word boundaries / the spaced-run collapse below).
_UNICODE_SPACES = frozenset(
    {
        0x00A0,  # NO-BREAK SPACE
        0x1680,  # OGHAM SPACE MARK
        0x2000,  # EN QUAD
        0x2001,  # EM QUAD
        0x2002,  # EN SPACE
        0x2003,  # EM SPACE
        0x2004,  # THREE-PER-EM SPACE
        0x2005,  # FOUR-PER-EM SPACE
        0x2006,  # SIX-PER-EM SPACE
        0x2007,  # FIGURE SPACE
        0x2008,  # PUNCTUATION SPACE
        0x2009,  # THIN SPACE
        0x200A,  # HAIR SPACE
        0x202F,  # NARROW NO-BREAK SPACE
        0x205F,  # MEDIUM MATHEMATICAL SPACE
        0x3000,  # IDEOGRAPHIC SPACE
    },
)

# ---------------------------------------------------------------------------
# Confusables (curated Latin look-alikes) and leetspeak
# ---------------------------------------------------------------------------

# Curated homoglyph map — Cyrillic / Greek / symbol look-alikes → Latin.  Keys
# are lower-case (we casefold before mapping, so upper-case look-alikes fold in
# too).  Intentionally conservative: only unambiguous look-alikes, so we do not
# mangle legitimate non-Latin text more than necessary.
_CONFUSABLES: dict[str, str] = {
    # Cyrillic
    "а": "a",
    "е": "e",
    "о": "o",
    "р": "p",
    "с": "c",
    "х": "x",
    "у": "y",
    "ѕ": "s",
    "і": "i",
    "ј": "j",
    "ԁ": "d",
    "һ": "h",
    "к": "k",
    "м": "m",
    "т": "t",
    "ь": "b",
    "ԛ": "q",
    "ԝ": "w",
    "г": "r",
    "п": "n",
    # Greek
    "α": "a",
    "ο": "o",
    "ρ": "p",
    "ν": "v",
    "ι": "i",
    "κ": "k",
    "ε": "e",
    "τ": "t",
    "υ": "u",
    "χ": "x",
    "γ": "y",
    "β": "b",
    "ϲ": "c",
    "μ": "u",
    # Symbol look-alikes
    "¢": "c",
    "€": "e",
    "₤": "l",
    "ø": "o",
    "đ": "d",
    "ł": "l",
}
_CONFUSABLE_TABLE = {ord(k): v for k, v in _CONFUSABLES.items()}

# Leetspeak digit/symbol → letter.  Applied ONLY inside tokens that already
# contain a letter (see :func:`_leet_fold`), so standalone numbers ("455",
# "2026", a price "$5") are never folded into words.
_LEET: dict[str, str] = {
    "4": "a",
    "@": "a",
    "3": "e",
    "1": "i",
    "0": "o",
    "5": "s",
    "$": "s",
    "7": "t",
    "+": "t",
    "8": "b",
    "9": "g",
    "6": "g",
    "2": "z",
}

_NON_WHITESPACE_RUN = re.compile(r"\S+")


def _leet_fold(text: str) -> str:
    """Fold leetspeak, but only within whitespace-delimited tokens that contain
    at least one ASCII letter.

    ``"a55"`` → ``"ass"`` (token has a letter), but ``"455"`` and ``"4 to 3"``
    are left untouched (no letter in those tokens), so a bare number is never
    turned into a word.
    """

    def fold(match: re.Match[str]) -> str:
        run = match.group(0)
        if not any(ch.isalpha() for ch in run):
            return run
        return "".join(_LEET.get(ch, ch) for ch in run)

    return _NON_WHITESPACE_RUN.sub(fold, text)


def deobfuscate(text: str) -> str:
    """Normalize ``text`` to what a human reads — defeating glyph/invisible
    obfuscation while preserving word structure.

    Steps: NFKD compatibility fold (fullwidth/mathematical/ligatures) → drop
    combining marks, format characters, and the explicit invisible set → map
    exotic spaces to a plain space → casefold → map confusables → leet-fold
    (letter-bounded).  Pure and idempotent on already-clean ASCII.
    """
    if not text:
        return ""

    text = unicodedata.normalize("NFKD", text)

    out: list[str] = []
    for ch in text:
        cp = ord(ch)
        if cp in _INVISIBLE:
            continue
        if unicodedata.category(ch) in _STRIP_CATEGORIES:
            continue
        if cp in _UNICODE_SPACES:
            out.append(" ")
            continue
        out.append(ch)
    text = "".join(out)

    text = text.casefold()
    text = text.translate(_CONFUSABLE_TABLE)
    return _leet_fold(text)


# A run of >= 3 single characters each separated by one-or-more non-word
# characters: "b a d", "b.a.d", "b-a-d".  Bounded to single-char elements (the
# inner ``\w`` are length 1) so normal multi-letter prose ("the rapist") is
# never collapsed — only deliberately spaced-out letters are.
_SPACED_RUN = re.compile(r"\w(?:[\W_]+\w){2,}")


def _collapse_spaced(text: str) -> str:
    """Collapse spaced-out single-character runs so ``"b a d"`` → ``"bad"``."""

    def collapse(match: re.Match[str]) -> str:
        return re.sub(r"[\W_]+", "", match.group(0))

    return _SPACED_RUN.sub(collapse, text)


# The run above also eats the last letter of the word in front ("such b a d" ->
# "suchbad"). This one takes only characters that stand alone, with the same separator
# all the way: "b.a.d b.a.d" is two words and "A, B, A, D" is a list. The letter behind
# an apostrophe ("that's a b a d") belongs to the word before it.
_ALONE_RUN = re.compile(
    r"(?<![^\W_])(?<![^\W_]['\u2019])[^\W_]"
    r"(?P<gap>[\W_])(?P=gap)*[^\W_](?:(?P=gap)+[^\W_])+(?![^\W_])"
)
_LONE_WORDS = "ai"  # letters that are a word by themselves


def _join_alone(text: str, *, keep_words: bool) -> str:
    """Put letters that stand alone together: ``"such b a d"`` → ``"such bad"``.

    With *keep_words* an "a" or "i" at either end stays a word: ``"such a b a d"`` →
    ``"such a bad"``. Without it, a run that starts with such a word and has digits
    stays as it is: "a 5 s wait" is a number and not a swear word.
    """

    def join(run: re.Match[str]) -> str:
        letters = re.sub(r"[\W_]+", "", run.group(0))
        if not keep_words:
            numbered = letters[0] in _LONE_WORDS and not letters.isalpha()
            return run.group(0) if numbered else letters
        first = int(letters[0] in _LONE_WORDS)
        last = len(letters) - int(letters[-1] in _LONE_WORDS)
        return " ".join(
            filter(None, (letters[:first], letters[first:last], letters[last:]))
        )

    return _ALONE_RUN.sub(join, text)


# Plural / possessive forms a banned word may carry and still be the banned
# word ("tiktoks", "tiktok's").  Before this, a banned ``tiktok`` let
# ``tiktoks`` straight through because ``\b`` failed after the ``k``.  Only
# these: broader suffixes turn real words into hits (``spic`` → ``spices`` /
# ``spicy``, ``cum`` → ``cumin``).  A word that should also catch every longer
# form is configured with a trailing ``*`` (``fuck*`` → ``fucking``,
# ``fucker``) — an explicit, per-word stem match.  The leading boundary is
# unchanged, so a banned word never matches the *tail* of another word
# (``therapist`` never trips ``rapist``).
WORD_SUFFIX = r"(?:s|'s|\u2019s)?"
STEM_MARKER = "*"


def _elongated(word: str) -> str:
    """Regex for *word* where a letter may be deliberately stretched.

    Each run of one character becomes a single quantifier (never ``x+x+x+``,
    which backtracks catastrophically on long near-misses).  A run of length
    ``n`` matches exactly ``n`` or a stretch of ``max(n, 3)`` or more — so
    ``tiiiktok`` hits ``tiktok`` but ``good`` (a 2-run) never hits ``god``.
    """
    parts: list[str] = []
    for run in re.finditer(r"(.)\1*", word):
        ch, n = run.group(1), len(run.group(0))
        esc = re.escape(ch)
        if not ch.isalnum():
            parts.append(esc * n)
        elif n >= 3:
            parts.append(f"{esc}{{{n},}}")
        else:
            parts.append(f"(?:{esc}{{{n}}}|{esc}{{3,}})")
    return "".join(parts)


def compile_word_pattern(word: str, *, elongation: bool = False) -> re.Pattern[str]:
    r"""Compile the matcher for one banned *word*, case-insensitive.

    ``\b<word>(s|'s)?\b``; a trailing ``*`` on the configured word instead
    matches any longer word starting with it.  With ``elongation=True``
    (anti-evasion pass) letters may be deliberately stretched (``tiiiktok``).
    """
    stem = word.endswith(STEM_MARKER)
    word = word.rstrip(STEM_MARKER)
    if not word.strip():
        return re.compile(r"(?!)")  # a stored "*" matches nothing, not everything
    body = _elongated(word) if elongation else re.escape(word)
    tail = r"\w*" if stem else rf"{WORD_SUFFIX}\b"
    return re.compile(rf"\b{body}{tail}", re.IGNORECASE)


@functools.lru_cache(maxsize=2048)
def _cached_pattern(word: str, elongation: bool) -> re.Pattern[str]:
    return compile_word_pattern(word, elongation=elongation)


_REPEATED = re.compile(r"(.)\1+", re.DOTALL)
# ``re.IGNORECASE`` lets an "i" match these two; casefolding alone does not.
_DOTS = str.maketrans({"\u0131": "i", "\u0307": None})


def _squeeze(text: str) -> str:
    """*text* with every run of one letter as a single letter, without case.

    A pattern of this module can only match where the squeezed word is a part of the
    squeezed text, stretched letters included. That test costs next to nothing.
    """
    return _REPEATED.sub(r"\1", text.casefold().translate(_DOTS))


def normalized_entry(word: str) -> tuple[str, bool]:
    """A listed word as a reader sees it, without its ``*``; and whether it had one.

    The ``*`` is looked for after de-obfuscation: a fullwidth one, or one with an
    invisible character behind it, is the same ``*``.
    """
    clean = deobfuscate(word)
    return clean.rstrip(STEM_MARKER), clean.endswith(STEM_MARKER)


@dataclasses.dataclass(frozen=True)
class _Entry:
    word: str
    #: The word as typed, squeezed; "" matches nothing.
    plain: str
    #: The de-obfuscated word with its ``*``, and squeezed without it.
    clean: str
    clean_squeezed: str


class WordMatcher:
    """One list of words, ready to look for in many messages.

    First a cheap look at which words can be in the message at all, then the exact
    patterns for only those. A message rarely gets past the first step, so a list of a
    thousand words stays fast. Get one with :func:`matcher_for`.
    """

    def __init__(self, words: Iterable[str]) -> None:
        entries = []
        for word in words:
            bare = word.rstrip(STEM_MARKER)
            clean, stem = normalized_entry(word)
            if stem and not word.endswith(STEM_MARKER) and len(clean.strip()) < 2:
                clean = ""  # "a\uff0a": saved before it was refused, never every a-word
            entries.append(
                _Entry(
                    word,
                    _squeeze(bare) if bare.strip() else "",
                    clean + STEM_MARKER * stem if clean else "",
                    _squeeze(clean),
                )
            )
        self._entries = tuple(entries)

    def plain(self, content: str) -> Iterator[tuple[str, re.Pattern[str]]]:
        """The words that can be in *content* as typed, with their exact pattern."""
        text = _squeeze(content)
        for entry in self._entries:
            if entry.plain and entry.plain in text:
                yield entry.word, _cached_pattern(entry.word, False)

    def disguised(self, views: Sequence[str]) -> Iterator[tuple[str, re.Pattern[str]]]:
        """The words that can be in one of *views*, with their anti-evasion pattern."""
        squeezed = [_squeeze(view) for view in views]
        for entry in self._entries:
            if entry.clean and any(entry.clean_squeezed in text for text in squeezed):
                yield entry.word, _cached_pattern(entry.clean, True)

    def find(self, content: str, *, strict: bool = False) -> str | None:
        """The first listed word that *content* trips, or ``None``.

        ``strict`` also reads disguised spellings.
        """
        if not content or not self._entries:
            return None
        for word, pattern in self.plain(content):
            if pattern.search(content):
                return word
        return self.find_disguised(content) if strict else None

    def find_disguised(self, content: str) -> str | None:
        views = _views(content)
        for word, pattern in self.disguised(views):
            if any(pattern.search(view) for view in views):
                return word
        return None


@functools.lru_cache(maxsize=256)
def _matcher(words: tuple[str, ...]) -> WordMatcher:
    return WordMatcher(words)


def matcher_for(words: Iterable[str]) -> WordMatcher:
    """The matcher of a list; the same list gets the same one back."""
    return _matcher(tuple(words))


def _views(content: str) -> tuple[str, ...]:
    """The de-obfuscated message, and copies with spaced-out letters put together.

    Collapsing can form new tokens ("a 5 5" -> "a55"), so those copies have their
    leetspeak folded once more.
    """
    norm = deobfuscate(content)
    if not norm:
        return ()
    if not _SPACED_RUN.search(norm):
        return (norm,)
    copies = (
        _collapse_spaced(norm),
        _join_alone(norm, keep_words=False),
        _join_alone(norm, keep_words=True),
    )
    return tuple(dict.fromkeys((norm, *(_leet_fold(copy) for copy in copies))))


def find_obfuscated_match(content: str, words: Iterable[str]) -> str | None:
    """Return the first word in ``words`` that ``content`` trips after
    de-obfuscation, or ``None``.

    The returned value is the *original* word from ``words`` (so the caller logs the
    configured term, not its normalized form).
    """
    return matcher_for(words).find_disguised(content) if content else None


def count_word_hits(content: str, words: Iterable[str]) -> dict[str, int]:
    """Count how often each word in ``words`` appears in ``content``.

    The swear jar's counter, built on the same matching as the prohibited-word
    filter so the two never disagree on what a word is: the exact pass
    (:func:`compile_word_pattern` on the raw text) and the anti-evasion pass
    (the de-obfuscated text and its spaced-run-collapsed copy, with stretched
    letters allowed). Per word the **largest** count over those views wins, so
    one occurrence is never counted twice because it shows in two views.
    Returns only words with a non-zero count, keyed by the configured word.
    """
    if not content:
        return {}
    matcher, views = matcher_for(words), _views(content)
    best: dict[str, int] = {}
    for word, pattern in matcher.plain(content):
        best[word] = len(pattern.findall(content))
    for word, pattern in matcher.disguised(views):
        best[word] = max(
            best.get(word, 0), *(len(pattern.findall(view)) for view in views)
        )
    return {word: count for word, count in best.items() if count}


def _merged_count(spans: list[tuple[int, int]]) -> int:
    """How many separate occurrences ``spans`` cover (overlaps merged)."""
    count, end = 0, -1
    for start, stop in sorted(spans):
        if start >= end:
            count += 1
            end = stop
        else:
            end = max(end, stop)
    return count


def count_occurrences(content: str, words: Iterable[str]) -> int:
    """How many occurrences of any of ``words`` appear in ``content``.

    Same matching as :func:`count_word_hits`, but one stretch of text counts
    **once** however many listed words match it (a server's extra ``shit``
    beside the built-in ``shit*``; ``fuck*`` beside ``motherf*``). Each view
    (raw, de-obfuscated, spaced-run-collapsed) is counted on its own with
    overlaps merged, and the largest view total wins. A message that mixes a
    plain and a spaced-out spelling of the same word can therefore count low
    (never high): the views do not share positions to merge across.
    """
    if not content:
        return 0
    matcher, views = matcher_for(words), _views(content)
    raw = [
        m.span()
        for _, pattern in matcher.plain(content)
        for m in pattern.finditer(content)
    ]
    per_view: list[list[tuple[int, int]]] = [[] for _ in views]
    for _, pattern in matcher.disguised(views):
        for spans, view in zip(per_view, views, strict=True):
            spans.extend(m.span() for m in pattern.finditer(view))
    # One list: a message of only invisible characters has no views at all.
    return max([_merged_count(raw), *(_merged_count(spans) for spans in per_view)])


# ---------------------------------------------------------------- censored spellings
#
# ``f*ck`` / ``f**k`` / ``sh*t`` / ``sh#t``: a writer hides letters behind
# ``*`` or ``#`` and everyone still reads the word. The matchers above never
# treat those as letters (and must not: the prohibited-word filter deletes,
# so a wildcard there would delete ordinary text). :func:`count_masked` is the
# swear jar's separate, counting-only pass over such words.

MASK_CHARS = "*#"
_MASKED_TOKEN = re.compile(r"[a-z0-9@$!*#]+", re.IGNORECASE)
_TOKEN_LEET = str.maketrans(
    {
        "0": "o",
        "1": "i",
        "3": "e",
        "4": "a",
        "5": "s",
        "7": "t",
        "@": "a",
        "$": "s",
        "!": "i",
    },
)
_MAX_MASKED_TOKEN = 32
_PLAIN_TAILS = ("", "s", "es")


def _mask_runs(token: str) -> list[tuple[str, int]]:
    """``f**k`` → ``[("f", 0), ("*", 2), ("k", 0)]``: letters, and mask runs
    with their length.
    """
    parts: list[tuple[str, int]] = []
    for run in re.finditer(r"\*+|[^*]", token):
        text = run.group(0)
        parts.append(("*", len(text)) if text[0] == "*" else (text, 0))
    return parts


def _masked_matches(token: str, stem: str, open_ended: bool) -> bool:
    """Whether ``token`` (letters + ``*``) can be ``stem`` with letters hidden.

    A mask run of ``n`` stars hides 0 to ``n`` letters of the stem (``f*ck``
    hides one, ``f*uck`` none, ``f**k`` two). Either at least half the stem's
    letters stay visible, or every star hides exactly one letter
    (``a*****e``, ``f***ing``). After the stem: anything when the word is
    open-ended (``fuck*``), otherwise nothing or a plural ``s`` / ``es``.
    """
    parts = _mask_runs(token)
    need_visible = (len(stem) + 1) // 2

    def walk(pi: int, si: int, visible: int, exact: bool) -> bool:
        if si == len(stem):
            if visible < need_visible and not exact:
                return False
            rest = "".join(text if n == 0 else "*" * n for text, n in parts[pi:])
            return open_ended or rest in _PLAIN_TAILS
        if pi == len(parts):
            return False
        text, n = parts[pi]
        if n == 0:
            return text == stem[si] and walk(pi + 1, si + 1, visible + 1, exact)
        return any(
            walk(pi + 1, si + k, visible, exact and k == n)
            for k in range(min(n, len(stem) - si), -1, -1)
        )

    return walk(0, 0, 0, True)


def count_masked(content: str, words: Iterable[str]) -> int:
    """Count words written with hidden letters (``f*ck``, ``sh#t``, ``f**king``)
    or swapped symbols the plain matcher misses (``sh!t``, ``5h1t``).

    Only a token with a mask **inside** it, or a swapped symbol, counts — ``*word*`` is Discord
    italics, not a censored spelling — and it needs at least two visible
    letters. A token the plain matcher already counts (``f*fuck``) is left to
    it, so nothing is counted twice. Counting only: never use this to delete.
    """
    if not content:
        return 0
    entries = []
    for word in words:
        clean, open_ended = normalized_entry(word)
        disguised = open_ended and not word.endswith(STEM_MARKER)
        stem = clean if disguised else word.rstrip(STEM_MARKER).lower()
        if len(stem) >= 3 and stem.isalpha():
            entries.append((stem, open_ended))
    if not entries:
        return 0
    plain = list(words)
    count = 0
    for match in _MASKED_TOKEN.finditer(content):
        raw = match.group(0)
        token = raw.strip(MASK_CHARS).lower()
        if len(token) > _MAX_MASKED_TOKEN:
            continue
        if sum(ch.isalpha() for ch in token) < 2:
            continue  # numbers ("455") and lone letters are never words here
        folded = token.translate(_TOKEN_LEET).replace("#", "*")
        if "*" not in folded and folded == token:
            continue  # nothing hidden or swapped: the plain matcher's job
        token = folded
        if count_occurrences(raw, plain):
            continue
        if any(
            _masked_matches(token, stem, open_ended) for stem, open_ended in entries
        ):
            count += 1
    return count


__all__ = [
    "MASK_CHARS",
    "WORD_SUFFIX",
    "WordMatcher",
    "compile_word_pattern",
    "count_masked",
    "count_occurrences",
    "count_word_hits",
    "deobfuscate",
    "find_obfuscated_match",
    "matcher_for",
    "normalized_entry",
]

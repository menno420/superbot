"""The shared engine of the speech styles: phrases first, meaning always.

A style is a :class:`Voice`: tables of phrases to say differently, plus optional
openings and closing lines. :func:`speak` applies it in **one pass**, longest
phrase first, so a replacement is never replaced again.

What it promises, for every style and strength:

* links, code, mentions, emoji, timestamps, commands, quotes, file names, e-mail
  addresses and anything with a digit stay exactly as written;
* numbers keep their unit ("5 dollars" stays "5 dollars");
* a capital in the middle of a sentence is read as a name and left alone;
* "no", "stop" and the like change only when they stand on their own, so
  "no idea" and "bus stop" keep their meaning. Tables never touch "not",
  "never" or "n't";
* no closing line after a question, or under a message about something sad;
* a sentence the tables have no word for still gets an opening or a closing line,
  so a locked member never seems to have escaped;
* the same message always comes out the same, with no network and no AI;
* a result over Discord's limit gives the original back, never a cut one.
"""

from __future__ import annotations

import functools
import random
import re
import zlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

# Discord's hard limit for a message body.
MAX_MESSAGE_LEN = 2000

LIGHT, STANDARD, STRONG = STRENGTHS = ("light", "standard", "strong")
DEFAULT_STRENGTH = STANDARD

# Spans that must survive verbatim, matched in this order of precedence.
PROTECTED = re.compile(
    r"```.*?```"  # code block
    r"|`[^`\n]+`"  # inline code
    r"|^>>> .*\Z"  # quote to the end: someone else's words
    r"|^> [^\n]*"  # quoted line
    r"|<a?:\w+:\d+>"  # custom emoji
    r"|<(?:@[!&]?|#)\d+>"  # user / role / channel mention
    r"|</[^>\n]+:\d+>"  # slash command mention
    r"|<t:-?\d+(?::[a-zA-Z])?>"  # timestamp
    r"|<id:\w+>"  # server guide link
    r"|<?https?://\S+>?"  # link (optionally <suppressed>)
    r"|:\w+:"  # :shortcode: emoji
    r"|[\w.+-]+@[\w-]+(?:\.[\w-]+)+"  # e-mail address
    r"|(?<!\w)@\w+"  # @name, @everyone (never pinged; keep them readable)
    r"|(?<!\S)[/!$]\w[\w-]*"  # a command someone mentions
    r"|\b[\w-]+(?:\.[\w-]+)+(?:/\S*)?"  # example.com/page, notes.txt
    r"|\b\w*\d\w*\b",  # 5, 10pm, 2nd, v2
    re.DOTALL | re.MULTILINE,
)

# Under these a catchphrase would be unkind.
_SERIOUS = re.compile(
    r"\b(?:died|dead|death|funeral|cancer|hospital|suicid\w*|grief|passed away"
    r"|crying|depress\w*|so sad|hurt(?:s|ing)?|emergency|scared)\b",
    re.IGNORECASE,
)
# After an opening ("Say, …") these may lose their capital; others may be names.
_LOWERABLE = frozenset(
    [
        "the",
        "a",
        "an",
        "we",
        "it",
        "it's",
        "this",
        "that",
        "he",
        "she",
        "they",
        "you",
        "my",
        "our",
        "there",
        "these",
        "those",
        "you're",
        "that's",
        "there's",
        "he's",
        "she's",
        "they're",
        "we're",
        "what",
        "what's",
        "when",
        "where",
        "where's",
        "who",
        "who's",
        "which",
        "why",
        "how",
        "is",
        "are",
        "was",
        "were",
        "do",
        "does",
        "did",
        "can",
        "could",
        "should",
        "would",
        "have",
        "has",
    ],
)

# Chat shorthand for a whole sentence, unless the next word belongs to it.
_CLAUSES = frozenset({"idk", "brb", "gtg"})
_CONTINUES = re.compile(
    r"(?:why|what|how|if|whether|where|when|who|which|about|in|after|to|now|soon"
    r"|and|but|or|because|cause|cuz|so|then|either|yet|though|tho|until|till)\b",
    re.IGNORECASE,
)

Phrases = Mapping[str, "str | tuple[str, ...]"]


@dataclass(frozen=True)
class Voice:
    """One style. Keys are lower-case; a tuple holds equal alternatives.

    A key that starts with ``^`` only matches as a clause of its own: "^no"
    matches "No, thanks" and "no!", not "no idea".
    """

    replies: Phrases = field(default_factory=dict)  # the whole message
    light: Phrases = field(default_factory=dict)
    standard: Phrases = field(default_factory=dict)  # light plus these
    strong: Phrases = field(default_factory=dict)  # standard plus these
    openers: tuple[str, ...] = ()
    closers: tuple[str, ...] = ()  # ", see?" joins; "Arrr!" is its own sentence
    closers_after_question: bool = False
    askers: tuple[str, ...] = ()  # openings that fit a question
    # Every other word, from Standard up ("sailing" → "sailin'").
    word: Callable[[str], str] | None = None


_OPENER_CHANCE = {LIGHT: 0.0, STANDARD: 0.15, STRONG: 0.35}
_CLOSER_CHANCE = {LIGHT: 0.0, STANDARD: 0.35, STRONG: 0.7}
_PLAIN_OPENER_CHANCE = 0.3  # of the sentences that had no word to swap


def is_serious(text: str) -> bool:
    """Whether a joke at the end of ``text`` would be unkind."""
    return _SERIOUS.search(text) is not None


def seeded_rng(text: str) -> random.Random:
    """The same text always rolls the same dice."""
    return random.Random(zlib.crc32(text.encode("utf-8", "surrogatepass")))


Transform = Callable[[str, random.Random, str], tuple[str, int]]
Finish = Callable[[str, int, random.Random], tuple[str, int]]


def rewrite_protected(
    text: str,
    transform: Transform,
    *,
    finish: Finish | None = None,
    rng: random.Random | None = None,
) -> tuple[str, int]:
    """Rewrite the prose of ``text`` around its protected spans.

    ``transform(segment, rng, before)`` gets each run of prose and the prose
    before it. The score is 0 exactly when nothing changed.
    """
    if not text or not text.strip():
        return text, 0
    rng = rng or seeded_rng(text)
    parts: list[str] = []
    score = pos = 0
    before = ""
    for start, end in [*(m.span() for m in PROTECTED.finditer(text)), (len(text),) * 2]:
        if start > pos:
            prose, n = transform(text[pos:start], rng, before)
            parts.append(prose)
            score += n
            before += text[pos:start]
        kept = text[start:end]
        parts.append(kept)
        if any(c.isdigit() for c in kept) and kept[:1] != "<":
            before += "0"  # a number stands before what follows
        pos = end
    out = "".join(parts)
    if finish is not None:
        out, score = finish(out, score, rng)
    if out == text or len(out) > MAX_MESSAGE_LEN:
        return text, 0
    return out, max(1, score)


@functools.lru_cache(maxsize=32)
def _compiled(keys: tuple[str, ...]) -> re.Pattern[str]:
    def one(key: str) -> str:
        return re.escape(key).replace("'", "['’]").replace(r"\ ", " +")

    names = sorted({k.lstrip("^") for k in keys}, key=len, reverse=True)
    phrases = "|".join(one(name) for name in names) or r"(?!)"
    return re.compile(
        rf"(?<![\w'’-])(?:(?:(?P<article>an?) +)?(?P<phrase>{phrases})(?![\w'’-])"
        r"|(?P<word>[^\W\d_]+(?:['’][^\W\d_]+)*))",
        re.IGNORECASE,
    )


def _pick(value: str | tuple[str, ...], rng: random.Random) -> str:
    return value if isinstance(value, str) else rng.choice(value)


def _capital(text: str) -> str:
    """``text`` with its first letter in upper case ("'tis" → "'Tis")."""
    return re.sub(r"[^\W\d_]", lambda m: m.group(0).upper(), text, count=1)


def _tables(voice: Voice, strength: str) -> dict[str, str | tuple[str, ...]]:
    table = dict(voice.light)
    if strength != LIGHT:
        table.update(voice.standard)
    if strength == STRONG:
        table.update(voice.strong)
    return table


def _swap(
    segment: str,
    rng: random.Random,
    before: str,
    *,
    table: Phrases,
    word: Callable[[str], str] | None,
) -> tuple[str, int]:
    changes = 0
    pattern = _compiled(tuple(table))

    def repl(match: re.Match[str]) -> str:
        nonlocal changes
        said = match.group(0)
        ahead = (before + segment[: match.start()]).rstrip(' *_~|"“(')
        starts = not ahead or ahead[-1] in ".!?…\n:"
        plain = match.group("word")
        if plain is not None:
            if word is None or (
                plain[:1].isupper() and not starts and not said.isupper()
            ):
                return said
            new = word(said)
            changes += new != said
            return new
        phrase, article = match.group("phrase"), match.group("article")
        key = re.sub(r" +", " ", phrase.lower().replace("’", "'"))
        rest = segment[match.end() :].lstrip(" ")
        alone = (starts or ahead[-1] in ",;-") and (not rest or rest[0] in ",.!?…\n;-")
        value = table.get(f"^{key}") if alone and article is None else None
        value = table.get(key) if value is None else value
        if value is None or ahead[-1:].isdigit():
            return said
        is_i = re.match(r"i\b", key) is not None
        shout = len(phrase) > 1 and phrase.isupper()
        if phrase[:1].isupper() and not (starts or shout or is_i or article):
            return said  # a capital mid-sentence: probably a name
        new = _pick(value, rng)
        if shout:
            new = new.upper()
        elif article is None and starts and phrase[:1].isupper():
            new = _capital(new)
        elif article and phrase[:1].isupper():
            return said
        if article:
            fixed = "an" if re.match(r"[aeiou]", new, re.IGNORECASE) else "a"
            new = f"{fixed if article.islower() else _capital(fixed)} {new}"
        changes += new != said
        if key in _CLAUSES and re.match(r"[^\W\d_]", rest):
            if not _CONTINUES.match(rest):
                new += ","  # "idk maybe later" is two sentences typed as one
        # A phrase that now ends a sentence starts a new one.
        return f"{new}\0" if phrase.endswith(",") and new[-1] in ".!?" else new

    out = pattern.sub(repl, segment)
    out = re.sub(r"\0(\s*)(\w?)", lambda m: m.group(1) + m.group(2).upper(), out)
    return out, changes


def _whole_reply(text: str, voice: Voice, rng: random.Random) -> str | None:
    match = re.fullmatch(r"(\s*)([^\W\d_][\w '’]*?)([\s.!?…]*)", text)
    if match is None:
        return None
    lead, core, tail = match.groups()
    value = voice.replies.get(core.lower().replace("’", "'"))
    if value is None:
        return None
    new = _pick(value, rng)
    if core.isupper() and len(core) > 2:
        new = new.upper()
    elif core[:1].isupper():
        new = _capital(new)
    return f"{lead}{new}{tail}"


def _dress(
    text: str,
    score: int,
    rng: random.Random,
    *,
    voice: Voice,
    strength: str,
) -> tuple[str, int]:
    """Now and then an opening or a closing line, where one fits."""
    open_roll, close_roll = rng.random(), rng.random()
    body = text.rstrip()
    # Nothing to swap: say it in the style anyway, or a lock looks broken.
    plain_text = not score
    words = len(PROTECTED.sub(" ", body).split()) if plain_text else len(body.split())
    if words < (3 if plain_text else 4) or body.isupper() or is_serious(body):
        return text, score
    asks = body.endswith("?")
    if plain_text:
        close_roll = -1.0  # always, at any strength
        open_roll = -1.0 if open_roll < _PLAIN_OPENER_CHANCE else 1.0
    first = body.split(maxsplit=1)[0]
    fits = (
        body[-1].isalpha()
        or body[-1] in ".!"
        or ((asks or plain_text) and voice.closers_after_question)
    )
    if plain_text and not fits:
        open_roll = -1.0  # an emoji or a question ends it: only an opening is left
    openers = voice.askers if asks and plain_text else () if asks else voice.openers
    if openers and open_roll < _OPENER_CHANCE[strength]:
        plain = first.islower() or first.lower().replace("’", "'") in _LOWERABLE
        if plain or first == "I" or first.startswith(("I'", "I’")):
            head = body[:1].lower() if plain else body[:1]
            return f"{rng.choice(openers)} {head}{body[1:]}", score + 2
    if voice.closers and close_roll < _CLOSER_CHANCE[strength] and fits:
        closer = rng.choice(voice.closers)
        if closer.startswith(","):
            return f"{body.rstrip('.!')}{closer}", score + 3
        stop = "." if body[-1].isalpha() and closer[:1].isupper() else ""
        return f"{body}{stop} {closer}", score + 3
    return text, score


def speak(
    text: str,
    voice: Voice,
    strength: str = DEFAULT_STRENGTH,
    *,
    rng: random.Random | None = None,
) -> tuple[str, int]:
    """Say ``text`` in ``voice``; return ``(text, score)``, score 0 = unchanged."""
    if strength not in STRENGTHS:
        strength = DEFAULT_STRENGTH
    rng = rng or seeded_rng(text)
    reply = _whole_reply(text, voice, rng)
    if reply is not None:
        return (reply, 1) if reply != text else (text, 0)
    return rewrite_protected(
        text,
        functools.partial(
            _swap,
            table=_tables(voice, strength),
            word=None if strength == LIGHT else voice.word,
        ),
        finish=functools.partial(_dress, voice=voice, strength=strength),
        rng=rng,
    )


__all__ = [
    "DEFAULT_STRENGTH",
    "LIGHT",
    "MAX_MESSAGE_LEN",
    "STANDARD",
    "STRENGTHS",
    "STRONG",
    "Voice",
    "is_serious",
    "rewrite_protected",
    "seeded_rng",
    "speak",
]

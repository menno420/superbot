"""Text → number: what a counting message says, or what an equation is worth.

Every function in this module is a pure function: no instance state,
no Discord types.  Tests can call them directly without spinning up a
cog.

The pipeline ``parse_message(content)`` accepts any user-typed string
and returns either an integer count or ``None`` (unrecognised input).
It tolerates word numbers ("twenty-one"), phrases ("a dozen"), Roman
numerals, number emoji (keycaps, clock faces, 💯, circled digits — see
``normalize_number_symbols``), and maths the way people write it
("(5! + 3⁴ − √81) / 2 = 96").  This module turns the text into tokens;
``expression`` works them out and lists the notation it knows.
"""

from __future__ import annotations

import difflib
import re
import unicodedata

from utils.written_maths._constants import (
    CUSTOM_EMOTE_PATTERN,
    EMOJI_NUMBER_MAPPING,
    FREE_LETTERS,
    INVISIBLE_CHARS,
    KEYCAP_PATTERN,
    LOG_SUBSCRIPT,
    MATH_CONSTANTS,
    MATH_FUNCTIONS,
    NUMBER_WORDS_SET,
    OPERATOR_MAPPING,
    ORDINAL_MAPPING,
    PHRASE_NUMBER_MAPPING,
    PHRASE_OPERATORS,
    PICTOGRAPH_NUMBER_MAPPING,
    ROMAN_NUMERAL_MAPPING,
    SMALL_LIMITS,
    SPACED_NUMBER_SYMBOLS,
    SUPERSCRIPT_RUN,
    SYMBOL_REPLACEMENTS,
    TYPED_LIMITS,
    word_to_num,
)
from utils.written_maths.expression import Token, evaluate, rounding_error

# Longest message (after emoji became digits) that is read at all.
MAX_LENGTH = 400

_LONGEST_NUMBER_WORD = max(map(len, NUMBER_WORDS_SET))
_THOUSANDS = re.compile(r"\d{1,3}(?:,\d{3})+")
_SERIES_LETTER = re.compile(r"[∑∏]\s*\(\s*([a-z])\s*=")
_INTEGRAL_LETTER = re.compile(r"(?<![a-z])d([a-z])(?![a-z])")
_TOKEN = re.compile(
    r"\d+\.\d+|(?<![\d.])\.\d+|\d+\.?|\*\*|//|=+|[^\W\d_]+|[^\w\s]",
)


def _custom_emote_text(match: re.Match[str]) -> str:
    """``<:num_20:…>`` → ``20``; ``<:twenty:…>`` → ``twenty``.

    A name holding digits keeps only its digits (no padding, so it composes
    with neighbours like any digit emoji); otherwise its words are kept.
    """
    name = match.group(1)
    digits = "".join(ch for ch in name if ch.isdigit())
    return digits if digits else " " + name.replace("_", " ") + " "


def _glyph_digits(ch: str) -> str:
    """``⑳``/``⒇``/``２``/``Ⅻ`` → their decimal digits; anything else unchanged."""
    if ch.isascii():
        return ch
    value = unicodedata.numeric(ch, None)
    if value is None or value != int(value) or value < 0:
        return ch  # not a number, or a fraction like ½
    return str(int(value))


def _plain(text: str) -> str:
    """Small characters as normal ones: ``ₙ₌₁`` → ``n=1``, ``¹⁶`` → ``16``."""
    return unicodedata.normalize("NFKC", text).replace("−", "-")


def _limits_text(match: re.Match[str]) -> str:
    symbol, *limits = (part for part in match.groups() if part)
    low, high = map(_plain, limits)
    return f"{symbol}({low} to {high}) "


def _power_text(match: re.Match[str]) -> str:
    power = _plain(match.group(0))
    return f"**{power}" if power.isdigit() else f"**({power})"


def normalize_number_symbols(content: str) -> str:
    """Rewrite emoji / Unicode symbols that depict numbers as plain digits.

    Runs before tokenising, and each symbol becomes bare digits with no
    separator, so adjacent symbols compose into one number exactly like
    typed digits do: ``🕑0️⃣`` → ``20``, ``2⃣0⃣`` → ``20``, ``①⑨`` → ``19``.

    Covered: keycaps with or without VS16 (``2️⃣`` / ``2⃣``), 🔟, clock faces
    (hour), 💯, 🥇🥈🥉, circled / parenthesised / full-width digits and
    numbers (``⑳``, ``⒇``, ``⑴``, ``２０``) and Roman-numeral characters (``Ⅻ``),
    by their Unicode numeric value; number symbols separated only by spaces
    join (``2️⃣ 0️⃣`` → ``20`` — Discord's picker adds a space after each
    emoji); superscripts as powers (``5²`` → ``5**2``), and Discord custom
    emotes by name (``<:twenty:123>`` → ``twenty``, ``<:num_5:123>`` → ``5``).
    """
    content = INVISIBLE_CHARS.sub("", content)
    content = SPACED_NUMBER_SYMBOLS.sub(r"\1", content)
    content = CUSTOM_EMOTE_PATTERN.sub(_custom_emote_text, content)
    content = KEYCAP_PATTERN.sub(r"\1", content)
    for emote, num_str in EMOJI_NUMBER_MAPPING.items():
        content = content.replace(emote, num_str)
    for symbol, num_str in PICTOGRAPH_NUMBER_MAPPING.items():
        content = content.replace(symbol, num_str)
    content = content.translate(SYMBOL_REPLACEMENTS)
    content = SMALL_LIMITS.sub(_limits_text, content)
    content = TYPED_LIMITS.sub(_limits_text, content)
    content = LOG_SUBSCRIPT.sub(lambda m: f"{m[1]}[{_plain(m[2])}]", content)
    content = SUPERSCRIPT_RUN.sub(_power_text, content)
    # Any other non-ASCII glyph whose Unicode value is a whole number
    # becomes that number's digits — directly, not via NFKC, which would
    # turn ⑴ into "(1)" and Ⅹ into the letter X (read as ×).
    content = "".join(_glyph_digits(ch) for ch in content)
    # NFKC folds what's left (full-width letters/operators); then drop
    # leftover variation selectors so they can't break tokenising.
    content = unicodedata.normalize("NFKC", content)
    return content.replace("\ufe0f", "")


def parse_message(content: str) -> int | None:
    """Parse user-typed text and return the embedded number, or None."""
    content = normalize_number_symbols(content).strip().lower()
    if len(content) > MAX_LENGTH:
        return None
    if _THOUSANDS.fullmatch(content):
        return int(content.replace(",", ""))
    tokens = tokenise(content)
    value = evaluate(tokens) if tokens else None
    if value is None or isinstance(value, int):
        return value
    nearest = round(value)
    # 139.99999999999997 is 140; a real fraction is cut off (7 / 2 → 3).
    if abs(value - nearest) <= min(0.01, rounding_error(value)):
        return nearest
    return int(value)


def equation_values(text: str) -> list[int | float | None]:
    """The value of each side of every ``=`` in *text*; None where a side can't
    be worked out.  Only symbols count: "one = 1" and "X = 10" are words here.
    """
    content = normalize_number_symbols(text).strip().lower()
    tokens = tokenise(content, words=False) if len(content) <= MAX_LENGTH else None
    if not tokens:
        return []
    sides: list[list[Token]] = [[]]
    depth = 0
    for token in tokens:
        if token.kind == "op" and token.value in ("(", ")"):
            depth += 1 if token.value == "(" else -1
        if depth == 0 and token == Token("op", "="):  # not the one in Σ(n=1 …)
            sides.append([])
        else:
            sides[-1].append(token)
    return [evaluate(side) if side else None for side in sides]


def _spell_out(content: str) -> str:
    """Phrases as their number or symbol: "a dozen", "divided by"."""
    for phrase, num in PHRASE_NUMBER_MAPPING.items():
        content = re.sub(rf"\b{re.escape(phrase)}\b", str(num), content)
    for phrase, symbol in PHRASE_OPERATORS.items():
        content = re.sub(rf"\b{re.escape(phrase)}\b", f" {symbol} ", content)
    return content


def tokenise(content: str, *, words: bool = True) -> list[Token] | None:
    """Split normalised, lower-case text into tokens, or None if a word in it
    means nothing here.

    ``words=False`` reads symbols only: no number words or Roman numerals, and
    two numbers side by side are an error instead of a sum.
    """
    if words:
        content = _spell_out(content)
    content = re.sub(r"\.{2,}", " … ", content)

    # The letters Σ, ∏ and ∫ give a value to; elsewhere x is "times".
    letters = set(_SERIES_LETTER.findall(content))
    integral = set(_INTEGRAL_LETTER.findall(content)) if "∫" in content else set()
    letters |= integral
    has_limits = bool(letters)

    # "twenty-one" is one number, but "pi-e" and "x-v" are subtractions.
    content = re.sub(
        r"(?<![a-z])([a-z]+)-(?=([a-z]+))",
        lambda m: (
            f"{m[1]} - "
            if any(_is_value(w, letters) for w in m.groups())
            else f"{m[1]} "
        ),
        content,
    )
    if words:
        content = split_concatenated_numbers(content)

    tokens: list[Token] = []
    pending: list[str] = []  # number words waiting to become one number

    def add_number(value: int | float) -> None:
        # Two numbers side by side add up: "100 25" is 125.
        if tokens and tokens[-1].kind in ("num", "const"):
            tokens.append(Token("op", "+"))
        tokens.append(Token("num", value))

    def finish_words() -> bool:
        if pending:
            number = parse_number_word(" ".join(pending))
            pending.clear()
            if number is None:
                return False
            add_number(number)
        return True

    for text in _TOKEN.findall(
        re.sub(f"([{''.join(FREE_LETTERS)}])", r" \1 ", content)
    ):
        word = _number_word(text, letters, has_limits) if words else None
        if word:
            pending.append(word)
            continue
        if not finish_words():
            return None
        if text[0].isdigit() or (text[0] == "." and len(text) > 1):
            if not words and tokens and tokens[-1].kind in ("num", "const"):
                return None
            add_number(float(text) if "." in text else int(text))
        elif text in letters:
            tokens.append(Token("var", text))
        elif text[0] == "d" and text[1:] in integral:
            tokens.append(Token("dvar", text[1:]))
        elif text in FREE_LETTERS:
            tokens.append(Token("free", text))
        elif text in OPERATOR_MAPPING:
            tokens.append(Token("op", OPERATOR_MAPPING[text]))
        elif text in MATH_FUNCTIONS:
            tokens.append(Token("func", text))
        elif text in MATH_CONSTANTS:
            tokens.append(Token("const", text))
        elif not text[0].isalpha():
            tokens.append(Token("op", "=" if text[0] == "=" else text))
        elif has_limits and text == "to":
            tokens.append(Token("op", "to"))
        else:
            roman = roman_to_int(text.upper()) if words else None
            if roman is None:
                return None
            add_number(roman)
    return tokens if finish_words() else None


def _is_value(word: str, letters: set[str]) -> bool:
    """True for a word that is a value on its own: ``pi``, ``xv``, Σ's ``n``."""
    if word in letters or word in MATH_CONSTANTS or word in MATH_FUNCTIONS:
        return True
    return word not in OPERATOR_MAPPING and roman_to_int(word.upper()) is not None


def _number_word(text: str, letters: set[str], has_limits: bool) -> str | None:
    """*text* as a number word, also when it is misspelled ("twnety")."""
    if text in NUMBER_WORDS_SET:
        return text
    if not text[0].isalpha() or (has_limits and text == "to"):
        return None
    if text in OPERATOR_MAPPING or text in FREE_LETTERS or text in letters:
        return None
    if text in MATH_FUNCTIONS or text in MATH_CONSTANTS:
        return None
    matches = difflib.get_close_matches(text, NUMBER_WORDS_SET, n=1, cutoff=0.8)
    return matches[0] if matches else None


def parse_number_word(text: str) -> int | None:
    """Resolve a number word or ordinal to its integer value."""
    lower = text.lower()
    if lower in ORDINAL_MAPPING:
        return ORDINAL_MAPPING[lower]
    return word_to_num(lower)


def split_concatenated_numbers(text: str) -> str:
    """Insert spaces between concatenated number words (e.g. ``twentyone``)."""
    text_lower = text.lower()
    result = ""
    i = 0
    while i < len(text_lower):
        match_found = False
        for j in range(min(len(text_lower), i + _LONGEST_NUMBER_WORD), i, -1):
            substr = text_lower[i:j]
            if substr in NUMBER_WORDS_SET:
                result += substr + " "
                i = j - 1
                match_found = True
                break
        if not match_found:
            result += text_lower[i]
        i += 1
    return result


def roman_to_int(s: str) -> int | None:
    """Convert a Roman numeral string to integer, or None if invalid."""
    i = 0
    num = 0
    while i < len(s):
        if i + 1 < len(s) and s[i : i + 2] in ROMAN_NUMERAL_MAPPING:
            num += ROMAN_NUMERAL_MAPPING[s[i : i + 2]]
            i += 2
        elif s[i] in ROMAN_NUMERAL_MAPPING:
            num += ROMAN_NUMERAL_MAPPING[s[i]]
            i += 1
        else:
            return None
    return num

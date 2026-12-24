"""Constants for reading numbers and written maths.

Every dict / set / regex / operator-table the parser consults lives
here as a module-level constant — there is no instance state, so the
parser is a pure-function pipeline.
"""

from __future__ import annotations

import math
import operator as op
import re
from collections.abc import Callable
from typing import Any

# Compiled regex patterns
NUMBER_PATTERN = re.compile(r"\d+")
WORD_PATTERN = re.compile(
    r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|"
    r"eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|"
    r"eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|"
    r"eighty|ninety|hundred|thousand|million|billion|trillion|"
    r"first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|"
    r"eleventh|twelfth|thirteenth|fourteenth|fifteenth|sixteenth|"
    r"seventeenth|eighteenth|nineteenth|twentieth)\b",
    re.IGNORECASE,
)

NUMBER_WORDS_SET: frozenset[str] = frozenset(
    {
        # Cardinal numbers
        "zero",
        "one",
        "two",
        "three",
        "four",
        "five",
        "six",
        "seven",
        "eight",
        "nine",
        "ten",
        "eleven",
        "twelve",
        "thirteen",
        "fourteen",
        "fifteen",
        "sixteen",
        "seventeen",
        "eighteen",
        "nineteen",
        "twenty",
        "thirty",
        "forty",
        "fifty",
        "sixty",
        "seventy",
        "eighty",
        "ninety",
        "hundred",
        "thousand",
        "million",
        "billion",
        "trillion",
        # Ordinal numbers
        "first",
        "second",
        "third",
        "fourth",
        "fifth",
        "sixth",
        "seventh",
        "eighth",
        "ninth",
        "tenth",
        "eleventh",
        "twelfth",
        "thirteenth",
        "fourteenth",
        "fifteenth",
        "sixteenth",
        "seventeenth",
        "eighteenth",
        "nineteenth",
        "twentieth",
    },
)

PHRASE_NUMBER_MAPPING: dict[str, int] = {
    "a couple": 2,
    "a few": 3,
    "several": 7,
    "a dozen": 12,
    "half a dozen": 6,
    "a half dozen": 6,
    "a bakers dozen": 13,
    "a score": 20,
    "a gross": 144,
    "a hundred": 100,
    "a thousand": 1000,
    "a million": 1000000,
    "one million": 1000000,
    "a billion": 1000000000,
    "one billion": 1000000000,
}

ORDINAL_MAPPING: dict[str, int] = {
    "first": 1,
    "second": 2,
    "third": 3,
    "fourth": 4,
    "fifth": 5,
    "sixth": 6,
    "seventh": 7,
    "eighth": 8,
    "ninth": 9,
    "tenth": 10,
    "eleventh": 11,
    "twelfth": 12,
    "thirteenth": 13,
    "fourteenth": 14,
    "fifteenth": 15,
    "sixteenth": 16,
    "seventeenth": 17,
    "eighteenth": 18,
    "nineteenth": 19,
    "twentieth": 20,
}

ROMAN_NUMERAL_MAPPING: dict[str, int] = {
    "I": 1,
    "IV": 4,
    "V": 5,
    "IX": 9,
    "X": 10,
    "XL": 40,
    "L": 50,
    "XC": 90,
    "C": 100,
    "CD": 400,
    "D": 500,
    "CM": 900,
    "M": 1000,
}

EMOJI_NUMBER_MAPPING: dict[str, str] = {
    "0️⃣": "0",
    "1️⃣": "1",
    "2️⃣": "2",
    "3️⃣": "3",
    "4️⃣": "4",
    "5️⃣": "5",
    "6️⃣": "6",
    "7️⃣": "7",
    "8️⃣": "8",
    "9️⃣": "9",
    "🔟": "10",
}

# Pictographs that depict a number — rewritten to digits before parsing so
# they compose with neighbouring digits: ``🕑0️⃣`` → ``20``.
# Clock faces read as their hour (🕐 1 … 🕛 12; the half-hour faces 🕜…🕧
# also read as the hour they show, so ``🕝`` is 2).
PICTOGRAPH_NUMBER_MAPPING: dict[str, str] = {
    **{chr(0x1F550 + i): str(i + 1) for i in range(12)},  # 🕐…🕛
    **{chr(0x1F55C + i): str(i + 1) for i in range(12)},  # 🕜…🕧
    "💯": "100",
    "🥇": "1",
    "🥈": "2",
    "🥉": "3",
}

# Keycap emoji: a digit, an optional VS16 (U+FE0F), then U+20E3.  Discord
# and some keyboards send the bare ``2⃣`` form without the VS16, which the
# literal EMOJI_NUMBER_MAPPING above misses.
KEYCAP_PATTERN = re.compile("([0-9])\ufe0f?\u20e3")

# Discord custom emotes arrive as ``<:name:id>`` / ``<a:name:id>``; the name
# is kept (``<:twenty:…>`` → ``twenty``) so number-named emotes count.
CUSTOM_EMOTE_PATTERN = re.compile(r"<a?:([A-Za-z0-9_]+):\d+>")

# A single number-depicting symbol (keycap, 🔟, 💯, clock face, circled /
# parenthesised / dingbat digit, digit-named custom emote).  Whitespace
# BETWEEN two of these is dropped, because Discord's emoji picker inserts a
# space after every emoji: a player picking 2️⃣ then 0️⃣ sends "2️⃣ 0️⃣" and
# means 20, not 2 + 0.  (Production log 2026-12-20: a 2️⃣0️⃣ count was
# rejected with "the next number should be 20"; the picker's trailing space
# is the likely cause — the raw text was not logged then, it is now.)
NUMBER_SYMBOL = (
    "(?:[0-9]\ufe0f?\u20e3|\U0001f51f|\U0001f4af|[\U0001f550-\U0001f567]"
    "|[\u2460-\u249b\u24ea-\u24ff\u2776-\u2793]|<a?:\\w*\\d\\w*:\\d+>)"
)
SPACED_NUMBER_SYMBOLS = re.compile(rf"({NUMBER_SYMBOL})\s+(?={NUMBER_SYMBOL})")

# Invisible characters some keyboards put inside emoji sequences (zero-width
# space / non-joiner / joiner, word joiner, text-presentation selector).
INVISIBLE_CHARS = re.compile("[\u200b-\u200d\u2060\ufe0e]")

# Superscripts mean a power: ``5²`` → ``5**2``, ``2⁻¹`` → ``2**(-1)``.
SUPERSCRIPT_RUN = re.compile("[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁽⁾ⁿ]+")

# Other ways to write the operators the parser knows.
SYMBOL_REPLACEMENTS = str.maketrans(
    {
        **dict.fromkeys("−–—﹣➖", "-"),
        **dict.fromkeys("➕", "+"),
        **dict.fromkeys("·⋅∙•∗✕✖⨯", "*"),
        **dict.fromkeys("÷∕⁄➗", "/"),
        # Before lower-casing: capital Σ and Π are operators, small π is 3.14….
        **dict.fromkeys("Σ∑", "∑"),
        **dict.fromkeys("Π∏", "∏"),
        "π": " pi ",
        "τ": " tau ",
        "φ": " phi ",
        "ϕ": " phi ",
        # Code formatting and escapes that come along when copying a message.
        "`": "",
        "\\": "",
    },
)

# Letters that stand for "any number"; see ``expression._FREE_SAMPLES``.
FREE_LETTERS = frozenset("θαβγδλω")

# The limits of Σ ∏ ∫ in small characters (``∫₀¹``, ``∑ₙ₌₁¹⁶``) or typed out
# (``∑_{n=1}^{16}``, ``∫_0^1``); both become ``∑(n=1 to 16)``.
_SUB = "[₀-₉₊₋₌ₐ-ₜᵢ]"
_SUP = "[⁰¹²³⁴-⁹⁺⁻ⁿ]"
SMALL_LIMITS = re.compile(rf"([∑∏∫])\s*({_SUB}+)\s*({_SUP}+)")
TYPED_LIMITS = re.compile(
    r"([∑∏∫])\s*_(?:\{([^{}]+)\}|(\w+))\s*\^(?:\{([^{}]+)\}|(\w+))",
)
LOG_SUBSCRIPT = re.compile(r"(log)\s*([₀-₉]+)", re.IGNORECASE)

# Operators and functions of more than one word.
PHRASE_OPERATORS: dict[str, str] = {
    "to the power of": "**",
    "raised to": "**",
    "divided by": "/",
    "multiplied by": "*",
    "square root of": "√",
    "cube root of": "∛",
    "squared": "**2",
    "cubed": "**3",
}

# ---------------------------------------------------------------------------
# DoS guards.  The parser runs on the on_message hot path for every message
# in a counting channel, so a single crafted expression must never be able
# to burn CPU or RAM.  The operations whose result can be far larger than
# their operands are bounded here BEFORE they run; ``expression`` checks every
# other result and limits the total work of one message.
# ---------------------------------------------------------------------------
MAX_POW_EXPONENT = 1000  # reject ``a ** b`` / ``a ^ b`` when ``abs(b)`` exceeds this
MAX_FACTORIAL = 1000  # reject ``n!`` / ``factorial(n)`` when ``n`` exceeds this
MAX_RESULT_BITS = 14_000  # about 4,200 digits; no whole number may be longer


def safe_pow(base: Any, exponent: Any) -> Any:
    """``base ** exponent`` with a bound on the exponent and on the result.

    The exponent cap stops ``9 ^ 9 ^ 9``; the size cap stops a chain that
    stays under it at every step, where the *base* is what grows.
    """
    if abs(exponent) > MAX_POW_EXPONENT:
        raise ValueError(f"exponent {exponent!r} exceeds limit {MAX_POW_EXPONENT}")
    if isinstance(base, int) and isinstance(exponent, int):
        if (abs(base).bit_length() - 1) * exponent > MAX_RESULT_BITS:
            raise ValueError("power too large")
    return op.pow(base, exponent)


def safe_factorial(n: Any) -> int:
    """``math.factorial`` with a bound, rejecting non-integers and negatives."""
    if isinstance(n, float):
        if not n.is_integer():
            raise ValueError("factorial of a non-integer")
        n = int(n)
    if not isinstance(n, int):
        raise TypeError("factorial expects an integer")
    if n < 0 or n > MAX_FACTORIAL:
        raise ValueError(f"factorial argument {n} outside 0..{MAX_FACTORIAL}")
    return math.factorial(n)


# Named constants usable in expressions, e.g. ``2 * pi`` or ``tau / 4``.
MATH_CONSTANTS: dict[str, float] = {
    "pi": math.pi,
    "e": math.e,
    "tau": math.tau,
    "phi": (1 + math.sqrt(5)) / 2,
}


def _signum(x: Any) -> int:
    return (x > 0) - (x < 0)


def _whole(x: Any) -> Any:
    """*x* without floating-point dust: 4.999999999999999 → 5."""
    if isinstance(x, float) and math.isfinite(x):
        nearest = round(x)
        # A few rounding steps, never a real fraction such as 10**12 + 0.75.
        if abs(x - nearest) <= min(1e-9, max(1e-15, 4 * math.ulp(x))):
            return nearest
    return x


def _sqrt(x: Any) -> Any:
    if isinstance(x, int) and x >= 0:
        root = math.isqrt(x)
        if root * root == x:
            return root  # exact, also for numbers a float can't hold
    return math.sqrt(x)


def _cbrt(x: Any) -> Any:
    # ``x ** (1/3)`` returns a complex number for negative x; preserve sign.
    return _whole(math.copysign(abs(x) ** (1.0 / 3.0), x))


def _log(x: Any, base: Any = 10) -> Any:
    if base == 10:
        return math.log10(x)
    return math.log2(x) if base == 2 else _whole(math.log(x, base))


def _round(x: Any, ndigits: Any = 0) -> Any:
    if abs(ndigits) > 15:  # round(5, -10**9) would build 10**10**9
        raise ValueError("too many digits")
    return round(x, int(ndigits))


def _choices(func: Callable[..., int]) -> Callable[..., int]:
    """``math.comb`` / ``math.perm``, refused when the result would be huge."""

    def bounded(n: Any, k: Any = None) -> int:
        n = _whole(n)
        k = n if k is None else _whole(k)
        if not (isinstance(n, int) and isinstance(k, int)):
            raise ValueError("needs whole numbers")
        picked = min(k, n - k) if func is math.comb else k
        if picked * n.bit_length() > MAX_RESULT_BITS:
            raise ValueError("too many combinations")
        return func(n, k)

    return bounded


# Whitelisted callables.  ``log2`` / ``log10`` need no entry: the tokenizer
# splits them into ``log`` + the base, which the evaluator reads as ``log₂``.
# Variadic builtins (min/max/sum) are wrapped so they accept positional args.
MATH_FUNCTIONS: dict[str, Callable[..., Any]] = {
    "abs": abs,
    "round": _round,
    "min": lambda *args: min(args),
    "max": lambda *args: max(args),
    "sum": lambda *args: sum(args),
    "sqrt": _sqrt,
    "cbrt": _cbrt,
    "factorial": safe_factorial,
    "floor": lambda x: math.floor(_whole(x)),
    "ceil": lambda x: math.ceil(_whole(x)),
    "trunc": lambda x: math.trunc(_whole(x)),
    "sign": _signum,
    "exp": math.exp,
    "ln": math.log,
    "log": _log,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "sinh": math.sinh,
    "cosh": math.cosh,
    "tanh": math.tanh,
    "degrees": math.degrees,
    "radians": math.radians,
    "gcd": lambda *args: math.gcd(*map(_whole, args)),
    "lcm": lambda *args: math.lcm(*map(_whole, args)),
    "hypot": math.hypot,
    "pow": safe_pow,
    "comb": _choices(math.comb),
    "perm": _choices(math.perm),
    "fmod": math.fmod,
}

# Word/symbol → arithmetic operator replacement.
OPERATOR_MAPPING: dict[str, str] = {
    "plus": "+",
    "minus": "-",
    "times": "*",
    "multipliedby": "*",
    "multiplied": "*",
    "multiply": "*",
    "x": "*",
    "×": "*",
    "dividedby": "/",
    "divided": "/",
    "divide": "/",
    "over": "/",
    "powerof": "**",
    "tothepowerof": "**",
    "mod": "%",
    "modulo": "%",
    "equals": "=",
    "equal": "=",
    "and": "+",
}


def word_to_num(text: str) -> int | None:
    """Minimal word-to-number converter (replaces the word2number package)."""
    _ONES = {
        "zero": 0,
        "one": 1,
        "two": 2,
        "three": 3,
        "four": 4,
        "five": 5,
        "six": 6,
        "seven": 7,
        "eight": 8,
        "nine": 9,
        "ten": 10,
        "eleven": 11,
        "twelve": 12,
        "thirteen": 13,
        "fourteen": 14,
        "fifteen": 15,
        "sixteen": 16,
        "seventeen": 17,
        "eighteen": 18,
        "nineteen": 19,
    }
    _TENS = {
        "twenty": 20,
        "thirty": 30,
        "forty": 40,
        "fifty": 50,
        "sixty": 60,
        "seventy": 70,
        "eighty": 80,
        "ninety": 90,
    }
    _MAGNITUDES = {
        "thousand": 1_000,
        "million": 1_000_000,
        "billion": 1_000_000_000,
        "trillion": 1_000_000_000_000,
    }
    words = text.lower().split()
    if not words:
        return None
    result = 0
    current = 0
    for word in words:
        if word == "and":
            continue
        if word in _ONES:
            current += _ONES[word]
        elif word in _TENS:
            current += _TENS[word]
        elif word == "hundred":
            current = (current or 1) * 100
        elif word in _MAGNITUDES:
            result += (current or 1) * _MAGNITUDES[word]
            current = 0
        else:
            return None
    return result + current

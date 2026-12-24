"""Check the equations in an AI answer before it is posted.

Language models are bad at sums: asked for complicated ways to write 140,
SuperBot offered ``7! - 460 = 140`` (it is 4580).  This works out every
equation in the answer with the counting game's calculator
(``utils.written_maths``).  A wrong one is

  1. left out, when it is an item in a list that is mostly right;
  2. otherwise the model is asked once more, told what is wrong;
  3. and what is still wrong then gets its real value, or a ``≠``.

An answer is full of things that look like equations and aren't (``3x + 2 = 8``,
``HP = 200``, "is not 5 + 3 = 9").  So an equation only counts as wrong when all
of it can be read, nothing around it changes its meaning, and no usual rounding
or second reading makes it right.  When in doubt the answer stays as it was.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from typing import NamedTuple

from utils.written_maths._constants import FREE_LETTERS, MATH_FUNCTIONS
from utils.written_maths.expression import rounding_error
from utils.written_maths.parsing import equation_values

logger = logging.getLogger("bot.services.ai_equation_check")

_MAX_EQUATIONS = 30  # per answer

# LaTeX, which models like and Discord shows as it is typed.  Commands that are
# not here stay, and an equation next to one is left alone.
_LATEX = [
    (re.compile(pattern), plain)
    for pattern, plain in (
        (r"\\[()\[\]]|\$\$|\\(?:left|right|displaystyle)(?![A-Za-z])", ""),
        (r"\\[,;:! ]", " "),
        (r"\\(?:times|cdot)(?![A-Za-z])", "×"),
        (r"\\div(?![A-Za-z])", "÷"),
        (r"\\pi(?![A-Za-z])", "π"),
        (r"\\theta(?![A-Za-z])", "θ"),
        (r"\\approx(?![A-Za-z])", "≈"),
        (r"\\neq?(?![A-Za-z])", "≠"),
        (r"\\[lc]?dots(?![A-Za-z])", "..."),
        (r"\\(ln|log|sin|cos|tan|exp|min|max|gcd)(?![A-Za-z])", r"\1"),
        (r"(?<=log)_\{?(\d+)\}?", None),
        (r"\^\{([^{}]*)\}", r"^(\1)"),
        (r"\\sqrt\{([^{}]*)\}", r"√(\1)"),
        (r"\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}", r"((\1)/(\2))"),
    )
]
_SMALL_DIGITS = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")

_SUPER_SUB = "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁽⁾₀₁₂₃₄₅₆₇₈₉"
_SYMBOLS = "-+*/^().,!=×÷·⋅−–√∛∜π∑Σ∏Π∫⌊⌋⌈⌉…$€£\\s" + _SUPER_SUB + "".join(FREE_LETTERS)
_FUNCTIONS = "|".join(sorted(MATH_FUNCTIONS, key=len, reverse=True))
_PIECE = (
    rf"[{_SYMBOLS}]|(?<![A-Za-z])\d[\d.,]*(?![A-Za-z_])|(?<=\d)x(?=\d)|(?<=\s)x(?=\s\d)"
    rf"|(?<![A-Za-z])(?:{_FUNCTIONS})(?=[\d{_SUPER_SUB}]*\s*\()"
    r"|(?<![A-Za-z])(?:pi|tau|phi|e)(?![A-Za-z])"
)
_RUN = re.compile(rf"(?:{_PIECE})+")
# Next to Σ or ∫, single letters and "to" belong to the sum.
_SERIES_RUN = re.compile(
    rf"(?:{_PIECE}|(?<![A-Za-z])(?:to|d?[a-z])(?![A-Za-z])|\d(?=[a-z]\b))+",
)
_CODE_SPAN = re.compile(r"`([^`\n]+)`")
_LIST_MARK = re.compile(r"\s*(?:[-*•+>]|\d+[.)])\s+")
_ENDS = re.compile(r"(?<![.\s])[.,;]\s+(?![+…])")  # a sentence or list goes on
_BOLD_END = re.compile(r"\*+!*\s*$")  # "**17 × 23 = 391**!"
_NOTE = re.compile(r"(?<=[\d!)])\s+\(")  # "= 140 (120 + 20)"

# A line with one of these may state a wrong equation on purpose.
_NOT_A_CLAIM = re.compile(
    r"≠|≈|\b(?:not|wrong|incorrect|false|never|joke|if|suppose|assume|pretend|instead"
    r"|about|approx\w*|roughly|around|binary|hex\w*|octal|modulo?|base|clock"
    r"|niet|geen|fout|onjuist|ongeveer|als)\b|n['’]t\b",
    re.IGNORECASE,
)
# The last word before an equation; any other word can be a part of the sum
# ("half of 10 + 2 = 7", "x 2 + 1 = 8").
_LEADS_IN = frozenset(
    [
        "is",
        "so",
        "then",
        "thus",
        "hence",
        "get",
        "gives",
        "because",
        "since",
        "that",
        "that's",
        "thats",
        "and",
        "or",
        "use",
        "try",
        "like",
        "by",
        "with",
        "means",
        "example",
        "dus",
        "en",
        "want",
    ],
)
_CONTINUES = re.compile(
    r"\s*(?:times|plus|minus|over|squared|cubed|percent|mod|[kmb]|thousand|million"
    r"|billion|hundred|dozen|x)\b|\s*[%^*/=<>|\[\\{}]|[A-Za-z_]",
    re.IGNORECASE,
)
# Notation that people read in more than one way.
_AMBIGUOUS = re.compile(
    r"%|!\s*!|\blog\s*\(|\b(?:sin|cos|tan)|\s!=|!=\s|[/÷]\s*[\d.]+\s*[(√π]|\d\.\d{3}(?!\d)"
    r"|^\s*[-−–]\s*\d+\s*(?:\^|\*\*|[⁰¹²³⁴⁵⁶⁷⁸⁹])",
)
_OPERATOR = re.compile(
    rf"[-+*/^!×÷·⋅−–√∛∜∑Σ∏Π∫⌊⌈{_SUPER_SUB}]|x|(?:{_FUNCTIONS})",
)
# "1 + 2 + … + 128" may be doubling: two terms don't show which row is meant.
_SHORT_ROW = re.compile(r"(?:^|[=(])[^+=(]*(?:\+[^+=(]*)?\+\s*(?:…|⋯|\.{2,})")
_PLAIN = re.compile(r"\s*[$€£]?\s*-?\d[\d,]*(?:\.\d+)?\s*")
_NUMBER = re.compile(r"-?\d[\d,]*(?:\.\d+)?")
_DECIMALS_AT_END = re.compile(r"=\s*-?\d+\.(\d+)\s*$")
_THOUSANDS = re.compile(r"(?<![\d.,])\d{1,3}(?:,\d{3})+(?![\d,])")


class Wrong(NamedTuple):
    """One wrong equation: where it is, what it says, what replaces it."""

    line: int
    start: int
    end: int
    text: str
    fixed: str


class Review(NamedTuple):
    wrong: list[Wrong]
    right_lines: set[int]


def review(answer: str, question: str = "") -> Review:
    """Every equation in *answer* that is certainly wrong.

    An equation that the member wrote (*question*) is a quote, not a claim.
    """
    asked = _squeezed(_without_latex(question))
    wrong: list[Wrong] = []
    right_lines: set[int] = set()
    seen = 0
    in_code = False
    for number, raw in enumerate(answer.split("\n")):
        line = _without_latex(raw)
        if line.lstrip().startswith("```"):
            in_code = not in_code
            continue
        if in_code or "=" not in line:
            continue
        mark = _LIST_MARK.match(raw)
        first = mark.end() if mark else 0
        for start, text in _equations(line, first):
            seen += 1
            if seen > _MAX_EQUATIONS:
                return Review(wrong, right_lines)
            fixed = _corrected(text)
            if fixed != text and start == first and raw.lstrip().startswith("-"):
                # "- 2 + 1 = -1" is a list item or a negative number.
                fixed = text if _corrected(f"-{text}") == f"-{text}" else fixed
            if fixed is None:
                continue
            if fixed == text:
                right_lines.add(number)
            elif not _NOT_A_CLAIM.search(line) and _squeezed(text) not in asked:
                wrong.append(Wrong(number, start, start + len(text), text, fixed))
    return Review(wrong, right_lines)


def _without_latex(line: str) -> str:
    r"""*line* with ``\sqrt{81} \times 2`` as ``√(81) × 2``."""
    if "\\" not in line and "log_" not in line:
        return line
    mark = _LIST_MARK.match(line)
    if mark:  # its "-" is no minus once the brackets around the maths are gone
        return line[: mark.end()] + _without_latex(line[mark.end() :])
    for _ in range(3):  # a root in a fraction in a power
        for pattern, plain in _LATEX:
            line = pattern.sub(
                plain if plain is not None else lambda m: m[1].translate(_SMALL_DIGITS),
                line,
            )
    return line


def _squeezed(text: str) -> str:
    return re.sub(r"[\s`*\\]", "", text).lower()


def _equations(line: str, first: int) -> list[tuple[int, str]]:
    """``(position, text)`` of each stretch of *line* that is only maths."""
    found: list[tuple[int, str]] = []
    spans = [(m.start(1), m.end(1)) for m in _CODE_SPAN.finditer(line)]
    for start, end in spans:
        if "=" in line[start:end]:
            found += _runs(line[start:end], start, 0)
    # Blank the code spans, so the rest is read without them.
    rest = list(line)
    for start, end in spans:
        rest[start - 1 : end + 1] = "`" * (end - start + 2)
    return found + _runs("".join(rest), 0, first)


def _runs(text: str, offset: int, first: int) -> list[tuple[int, str]]:
    pattern = _SERIES_RUN if re.search("[∑Σ∏Π∫]", text) else _RUN
    found = []
    for match in pattern.finditer(text, first):
        start = match.start()
        for piece_start, piece_end in _pieces(match.group(0)):
            begin, stop = start + piece_start, start + piece_end
            context = first
            if text[begin : begin + 2] == "= " and text[begin - 1 : begin] not in tuple(
                "<>!:=≠",
            ):
                # "Total = 5 + 3 = 8": whatever the total is, 5 + 3 is 8.
                begin += 1
                while begin < stop and text[begin] in " \t*":
                    begin += 1
                context = begin
            if "=" in text[begin:stop] and _stands_alone(text, context, begin, stop):
                found.append((offset + begin, text[begin:stop]))
    return found


def _pieces(run: str) -> list[tuple[int, int]]:
    """Cut a run at the end of a sentence and trim what is only layout."""
    cuts = [0]
    for match in _ENDS.finditer(run):
        if run.count("(", 0, match.start()) <= run.count(")", 0, match.start()):
            cuts.append(match.end())
    pieces = []
    for start, end in zip(cuts, [*cuts[1:], len(run)], strict=True):
        note = _NOTE.search(run, max(run.rfind("=", start, end), start), end)
        if note:
            cut = _before_note(run[start:end], note.start() - start)
            if cut is None:
                continue
            end = start + cut
        bold = _BOLD_END.search(run, start, end)
        end = bold.start() if bold else end
        while start < end and run[start] in " \t*.,;":
            start += 1
        while start < end and run[end - 1] in " \t*.,;-–−+/":
            end -= 1
        pieces.append((start, end))
    return pieces


def _before_note(text: str, cut: int) -> int | None:
    """Where the equation ends when brackets follow it: "= 140 (120 + 20)" is
    an explanation, "= 2 (1 + 2)" is a multiplication.  ``None``: can't tell.
    """
    whole = text.rstrip(" \t*.,;")
    if _corrected(whole.lstrip()) == whole.lstrip():
        return len(whole)
    inside = equation_values(whole[cut:])
    if not inside or inside[0] is None:
        return cut  # words: "= 136 (the sum of 1-16)"
    sides = equation_values(text[:cut])
    return cut if inside[0] in sides else None


def _stands_alone(text: str, first: int, start: int, end: int) -> bool:
    """True when the words around ``text[start:end]`` are not part of the sum."""
    if start == end or text[start] in "+/^!=×÷·⋅)":
        return False
    before = text[first:start].rstrip(" \t*_`\"'“”(")
    if before:
        last = before[-1]
        if last.isalnum() or last in "'’":
            if text[start] in "-−–" or before.split()[-1].lower() not in _LEADS_IN:
                return False
        elif last in "+-−–*/^=<>≠≈%×÷)|]}\\" and last not in "–":
            return False
    after = text[end:].lstrip("*_")
    return not _CONTINUES.match(after)


def _corrected(text: str) -> str | None:
    """*text* when it is right, a true version of it when it is wrong, and
    ``None`` when that can't be said.
    """
    plain = re.sub(r"[$€£]", "", text)
    if not re.search(rf"\b(?:{_FUNCTIONS})\b", plain):
        plain = _THOUSANDS.sub(lambda m: m[0].replace(",", ""), plain)
    if not any(_OPERATOR.search(side) for side in plain.split("=")):
        return None  # "5 = 5", "(2) = 10"
    values = equation_values(plain)
    if len(values) < 2 or any(value is None for value in values):
        return None
    try:
        pairs = zip(values, values[1:], strict=False)
        right = all(_agree(a, b, plain) for a, b in pairs)
    except OverflowError:
        return None  # a whole number too long to compare with a fraction
    if right:
        return text
    # "2 + 2 = 4!" is a cheerful four, not 24.
    if plain.endswith("!") and _corrected(plain.rstrip("!")) == plain.rstrip("!"):
        return text
    if _AMBIGUOUS.search(plain) or _SHORT_ROW.search(plain):
        return None
    head, _, tail = text.rpartition("=")
    if len(values) == 2 and _PLAIN.fullmatch(tail):
        value = values[0]
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        if isinstance(value, int) and abs(value) < 10**15:
            written = f"{value:,}" if "," in tail else str(value)
            return f"{head}={_NUMBER.sub(written, tail, count=1)}"
        if isinstance(value, float) and 0.01 <= abs(value) < 10**9:
            exact = abs(value - round(value, 4)) <= rounding_error(value)
            sign, written = ("=", f"{value:.4f}") if exact else ("≈", f"{value:.2f}")
            return f"{head}{sign}{_NUMBER.sub(written.rstrip('0'), tail, count=1)}"
    # Only the "=" that is wrong: "4 = 2 + 3 = 5" becomes "4 ≠ 2 + 3 = 5".
    signs = _outer_equals(text)
    if len(signs) != len(values) - 1:
        return None
    for place, a, b in zip(signs, values, values[1:], strict=False):
        if not _agree(a, b, plain):
            text = f"{text[:place]}≠{text[place + 1 :]}"
    return text


def _outer_equals(text: str) -> list[int]:
    """Positions of every ``=`` outside brackets (not the one in Σ(n=1 …))."""
    depth = 0
    found = []
    for position, character in enumerate(text):
        depth += (character == "(") - (character == ")")
        if character == "=" and depth == 0:
            found.append(position)
    return found


def _agree(left: float | None, right: float | None, text: str) -> bool:
    """Equal, or as equal as a rounded number in a chat message is."""
    if left is None or right is None:
        return False
    if isinstance(left, int) and isinstance(right, int):
        return left == right
    gap = abs(left - right)
    size = max(abs(left), abs(right))
    if gap <= rounding_error(size):
        return True
    if isinstance(left, int) or isinstance(right, int):
        # 10 / 3 = 3; but 140.5 written for a whole 140 is wrong.
        fraction = left if isinstance(right, int) else right
        if abs(fraction - round(fraction)) > 1e-9:
            return gap < 1 and "." not in text
    shown = _DECIMALS_AT_END.search(text)
    if shown:
        # "25.1575 = 25.16": as exact as the decimals that are written.
        return gap <= max(10.0 ** -len(shown[1]), 0.001 * size)
    return gap <= max(0.01 * size, 0.01)


def _drop_list_items(answer: str, found: Review) -> tuple[str, list[Wrong]]:
    """Leave wrong equations out of a list that also has right ones."""
    lines = answer.split("\n")
    items = {n for n, line in enumerate(lines) if _LIST_MARK.match(line)}
    if not items & found.right_lines:
        return answer, found.wrong
    dropped = {w.line for w in found.wrong if w.line in items - found.right_lines}
    kept = [w for w in found.wrong if w.line not in dropped]
    if not dropped:
        return answer, kept
    left = "\n".join(line for n, line in enumerate(lines) if n not in dropped)
    return left, kept


def _repair(answer: str, question: str) -> str:
    """Make what is still wrong true, without the model."""
    answer, _ = _drop_list_items(answer, review(answer, question))
    lines = answer.split("\n")
    # From right to left, so that a change never moves the next one.
    wrong = sorted(review(answer, question).wrong, reverse=True)
    for item in wrong:
        line = _without_latex(lines[item.line])
        lines[item.line] = line[: item.start] + item.fixed + line[item.end :]
    return "\n".join(lines)


def _constraint(wrong: list[Wrong]) -> str:
    facts = "; ".join(
        f"you wrote '{w.text.strip()}', but {w.fixed.strip()}" for w in wrong
    )
    return (
        "MATHS CORRECTION: your previous reply contained wrong equations: "
        f"{facts}. Write the reply again with correct maths. Do not mention this"
        " correction."
    )


async def checked(
    answer: str,
    question: str,
    ask_again: Callable[[str], Awaitable[str]],
) -> str:
    """*answer* without wrong equations.

    *ask_again* gets the correction for the model and returns its new answer,
    or ``""``.  Never raises: a fault here must not cost the member the answer.
    """
    try:
        # In a thread: working out thirty Σ's must not hold up the bot.
        found = await asyncio.to_thread(review, answer, question)
        if not found.wrong:
            return answer
        logger.info(
            "ai_equation_check: %d wrong: %s",
            len(found.wrong),
            [ascii(w.text[:80]) for w in found.wrong],
        )
        shorter, left = _drop_list_items(answer, found)
        if not left and len(found.wrong) <= len(found.right_lines):
            return shorter
        first = await asyncio.to_thread(_repair, answer, question)
        again = await ask_again(_constraint(left or found.wrong))
        if not again:
            return first
        if not left:
            # A mostly wrong list: keep the try with more right items.
            second = await asyncio.to_thread(review, again, question)
            if len(second.right_lines) < len(found.right_lines):
                return first
        return await asyncio.to_thread(_repair, again, question)
    except Exception:  # noqa: BLE001 — a check, never a reason to stay silent
        logger.warning("ai_equation_check: failed; answer unchanged", exc_info=True)
        return answer

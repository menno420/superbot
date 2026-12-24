"""Evaluate one tokenised maths expression from a counting message.

A small recursive-descent parser over the tokens ``parsing.tokenise`` makes.
It computes while it reads; there is no ``eval`` and no Python syntax, so the
notation is the written one:

  * ``√81``, ``∛27``, ``5!``, ``2^3^2`` (right to left), ``2(3+4)``, ``2π``
  * ``sin²(θ)``, ``log₂(64)``, ``|−7|``, ``⌊19.5⌋``, ``⌈19.5⌉``
  * ``Σ(n=1 to 16) n``, ``∏(n=1 to 5) n``, ``∫(0 to 1) 3x² dx``
  * ``1 + 2 + 3 + … + 16`` (evenly spaced terms)
  * ``a = b = c``: every side must be equal; the last one is the answer

This runs in the event loop for every message in a counting channel, so every
evaluation has one budget (``_MAX_WORK``) and every whole number a maximum
size (``MAX_RESULT_BITS``).  Pure functions; no Discord types.
"""

from __future__ import annotations

import math
from typing import Any, NamedTuple

from utils.written_maths._constants import (
    MATH_CONSTANTS,
    MATH_FUNCTIONS,
    MAX_RESULT_BITS,
    safe_factorial,
    safe_pow,
)


class Token(NamedTuple):
    """``kind`` is num / func / const / var / free / dvar / op."""

    kind: str
    value: Any


class ExpressionError(ValueError):
    """The text is not an expression, or it costs too much to work out."""


_END = Token("end", None)
_MAX_DEPTH = 40
_MAX_WORK = 10_000
_MAX_LOOP = 1_000  # terms in one Σ / ∏

# A letter such as θ has no value.  The expression only counts when the
# answer is the same whatever it is: sin²(θ) + cos²(θ) is 1, θ + 1 is nothing.
# Samples can't prove that for a function with steps or corners (sign(θ) is 1
# for every positive θ), so those are refused next to such a letter.
_FREE_SAMPLES = (0.7345, -1.1873, 2.4519, -3.3071)
_STEPPED = frozenset(
    ("abs", "round", "min", "max", "floor", "ceil", "trunc", "sign", "fmod"),
)
_STEPPED_SYMBOLS = frozenset(("⌊", "⌈", "|", "//", "%"))

_FACTOR_START = frozenset("(√∛∜⌊⌈∑∏∫")
_CLOSING = {"(": ")", "⌊": "⌋", "⌈": "⌉", "|": "|"}

# 5-point Gauss-Legendre nodes and weights.  An integral is worked out with
# both numbers of slices; when the answers differ, it has no reliable value
# (∫ 1/x from 0, or a wave too fast for the slices).
_PANELS = (16, 23)
_GAUSS = (
    (0.0, 0.5688888888888889),
    (-0.5384693101056831, 0.4786286704993665),
    (0.5384693101056831, 0.4786286704993665),
    (-0.9061798459386640, 0.2369268850561891),
    (0.9061798459386640, 0.2369268850561891),
)


def evaluate(tokens: list[Token]) -> int | float | None:
    """The value of *tokens*, or ``None`` when they don't make sense."""
    has_free = any(token.kind == "free" for token in tokens)
    if has_free and any(
        token.value in (_STEPPED if token.kind == "func" else _STEPPED_SYMBOLS)
        for token in tokens
    ):
        return None
    samples = _FREE_SAMPLES if has_free else _FREE_SAMPLES[:1]
    try:
        results = [_Evaluator(tokens, sample).run() for sample in samples]
    except (ArithmeticError, TypeError, ValueError):
        return None
    if all(_same(results[0], other) for other in results[1:]):
        return results[0]
    return None


def rounding_error(value: float) -> float:
    """How far a calculated *value* may be off the exact answer."""
    size = abs(value)
    return max(min(1e-9 * max(1.0, size), 1e-3), 64 * math.ulp(size))


def _same(left: Any, right: Any) -> bool:
    if isinstance(left, int) and isinstance(right, int):
        return left == right
    return abs(left - right) <= rounding_error(max(abs(left), abs(right)))


class _Evaluator:
    def __init__(self, tokens: list[Token], free_value: float) -> None:
        self.tokens = tokens
        self.free_value = free_value
        self.pos = 0
        self.depth = 0
        self.work = 0
        self.bound: dict[str, Any] = {}

    # --- token helpers -----------------------------------------------------

    @property
    def current(self) -> Token:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else _END

    def at(self, *symbols: str) -> bool:
        return self.current.kind == "op" and self.current.value in symbols

    def take(self, *symbols: str) -> bool:
        if self.at(*symbols):
            self.pos += 1
            return True
        return False

    def expect(self, *symbols: str) -> None:
        if not self.take(*symbols):
            raise ExpressionError(f"expected {symbols}, found {self.current}")

    def checked(self, value: Any) -> Any:
        """Pay for *value* and refuse what can't be a count."""
        self.work += 1
        if isinstance(value, int):
            bits = value.bit_length()
            if bits > MAX_RESULT_BITS:
                raise ExpressionError("number too large")
            self.work += bits // 256
        elif not isinstance(value, float) or not math.isfinite(value):
            raise ExpressionError("not a real number")
        if self.work > _MAX_WORK:
            raise ExpressionError("too much work")
        return value

    # --- grammar -----------------------------------------------------------

    def run(self) -> Any:
        value = self.sum()
        while self.take("="):
            right = self.sum()
            if not _same(value, right):
                raise ExpressionError("the two sides differ")
            value = right
        if self.current is not _END:
            raise ExpressionError(f"unexpected {self.current}")
        return value

    def sum(self) -> Any:
        value = self.product()
        added: list[Any] | None = [value]  # the terms, while all are added
        while self.at("+", "-", "…"):
            if self.take("…"):
                value = self.checked(value + self.skipped_terms(added))
                added = None
                continue
            minus = self.current.value == "-"
            self.pos += 1
            if not minus and self.at("…"):
                continue
            term = self.product()
            value = self.checked(value - term if minus else value + term)
            if minus:
                added = None
            elif added is not None:
                added.append(term)
        return value

    def skipped_terms(self, added: list[Any] | None) -> int:
        """After ``1 + 2 + 3 + …``: the terms left out, plus the last one."""
        self.expect("+")
        last = self.product()
        if not added or not all(isinstance(n, int) for n in [*added, last]):
            raise ExpressionError("'…' needs whole numbers added together")
        step = added[1] - added[0] if len(added) > 1 else 1
        even = all(b - a == step for a, b in zip(added, added[1:], strict=False))
        if not even or step == 0 or (last - added[-1]) % step:
            raise ExpressionError("'…' needs evenly spaced terms")
        count = (last - added[-1]) // step
        if count < 1:
            raise ExpressionError("'…' runs the wrong way")
        return count * (added[-1] + step + last) // 2

    def product(self) -> Any:
        value = self.signed()
        while True:
            if self.take("*"):
                value = value * self.signed()
            elif self.take("/"):
                divisor = self.signed()
                whole = isinstance(value, int) and isinstance(divisor, int)
                if whole and value % divisor == 0:
                    value = value // divisor  # stays exact for big numbers
                else:
                    value = value / divisor
            elif self.take("//"):
                value = value // self.signed()
            elif self.take("%"):
                value = value % self.signed()
            elif (
                self.current.kind in ("num", "func", "const", "var", "free")
                or self.at(*_FACTOR_START)
            ):  # fmt: skip
                value = value * self.power()  # 2(3 + 4), 2π, 3√4
            else:
                return value
            value = self.checked(value)

    def signed(self) -> Any:
        self.depth += 1
        if self.depth > _MAX_DEPTH:
            raise ExpressionError("nested too deeply")
        try:
            if self.take("-"):
                return -self.signed()
            if self.take("+"):
                return self.signed()
            return self.power()
        finally:
            self.depth -= 1

    def power(self) -> Any:
        base = self.factorials()
        if self.take("**", "^"):
            return self.checked(safe_pow(base, self.signed()))
        return base

    def factorials(self) -> Any:
        value = self.atom()
        while self.take("!"):
            value = self.checked(safe_factorial(value))
        return value

    def atom(self) -> Any:
        kind, symbol = self.current
        self.pos += 1
        if kind == "num":
            return self.checked(symbol)
        if kind == "const":
            return self.checked(MATH_CONSTANTS[symbol])
        if kind == "free":
            # Each letter gets its own value, so θ − α is not 0.
            return self.checked(self.free_value * (1 + ord(symbol) % 97 / 10))
        if kind == "var":
            if symbol not in self.bound:
                raise ExpressionError(f"{symbol} has no value here")
            return self.checked(self.bound[symbol])
        if kind == "func":
            return self.function(symbol)
        if kind == "op":
            if symbol in ("√", "∛", "∜"):
                return self.root(symbol)
            if symbol in _CLOSING:
                return self.group(symbol)
            if symbol in ("∑", "∏"):
                return self.series(symbol)
            if symbol == "∫":
                return self.integral()
        raise ExpressionError(f"unexpected {symbol!r}")

    def nested_atom(self) -> Any:
        """An atom without brackets around it, as in ``√√81``."""
        self.depth += 1
        if self.depth > _MAX_DEPTH:
            raise ExpressionError("nested too deeply")
        try:
            return self.atom()
        finally:
            self.depth -= 1

    def group(self, opening: str) -> Any:
        value = self.sum()
        self.expect(_CLOSING[opening])
        if opening == "⌊":
            return self.checked(MATH_FUNCTIONS["floor"](value))
        if opening == "⌈":
            return self.checked(MATH_FUNCTIONS["ceil"](value))
        return abs(value) if opening == "|" else value

    def root(self, symbol: str) -> Any:
        value = self.nested_atom()
        if symbol == "∛":
            return self.checked(MATH_FUNCTIONS["cbrt"](value))
        value = MATH_FUNCTIONS["sqrt"](value)
        if symbol == "∜":
            value = MATH_FUNCTIONS["sqrt"](value)
        return self.checked(value)

    def function(self, name: str) -> Any:
        exponent = None
        if self.take("**", "^"):  # sin²(θ) is (sin θ)²
            if self.current.kind != "num":
                raise ExpressionError("a function's power must be a number")
            exponent = self.current.value
            self.pos += 1
        base = self.log_base() if name == "log" else None
        if self.take("("):
            args = [self.sum()]
            while self.take(","):
                args.append(self.sum())
            self.expect(")")
        else:
            args = [self.nested_atom()]  # log₂64, sqrt 16
        if base is not None:
            args.append(base)
        value = self.checked(MATH_FUNCTIONS[name](*args))
        if exponent is not None:
            value = self.checked(safe_pow(value, exponent))
        return value

    def log_base(self) -> Any:
        """The base in ``log₂(…)`` (written ``log[2]``) or ``log2(…)``."""
        if self.take("["):
            base = self.sum()
            self.expect("]")
            return base
        following = self.tokens[self.pos + 1 : self.pos + 2]
        if self.current.kind == "num" and following == [Token("op", "(")]:
            base = self.current.value
            self.pos += 1
            return base
        return None

    def limits(self) -> tuple[Any, Any]:
        low = self.sum()
        self.expect("to")
        high = self.sum()
        self.expect(")")
        return low, high

    def series(self, symbol: str) -> Any:
        self.expect("(")
        kind, name = self.current
        if kind != "var" or name in self.bound:
            raise ExpressionError("a series needs its own letter")
        self.pos += 1
        self.expect("=")
        low, high = self.limits()
        if not (isinstance(low, int) and isinstance(high, int)):
            raise ExpressionError("a series runs over whole numbers")
        if not 0 <= high - low < _MAX_LOOP:
            raise ExpressionError("a series is empty or too long")
        body = self.pos
        total: Any = 0 if symbol == "∑" else 1
        try:
            for number in range(low, high + 1):
                self.pos = body
                self.bound[name] = number
                term = self.product()
                total = self.checked(total + term if symbol == "∑" else total * term)
        finally:
            self.bound.pop(name, None)
        return total

    def integral(self) -> Any:
        self.expect("(")
        low, high = self.limits()
        names = (t.value for t in self.tokens[self.pos :] if t.kind == "dvar")
        name = next(names, None)
        if name is None or name in self.bound:
            raise ExpressionError("an integral needs its own dx")
        body = self.pos
        results = []
        try:
            for panels in _PANELS:
                half = 1 / panels / 2
                total = 0.0
                for panel in range(panels):
                    for node, weight in _GAUSS:
                        # x = 3t² − 2t³ slows down near both ends, so √x from
                        # 0 is as exact as a smooth function.
                        t = (2 * panel + 1 + node) * half
                        self.pos = body
                        self.bound[name] = low + (high - low) * t * t * (3 - 2 * t)
                        total += weight * 6 * t * (1 - t) * self.sum()
                        if self.current != Token("dvar", name):
                            raise ExpressionError("expected dx")
                results.append(self.checked(total * half * (high - low)))
        finally:
            self.bound.pop(name, None)
        if abs(results[0] - results[1]) > 1e-6 * max(1.0, abs(results[1])):
            raise ExpressionError("the integral has no reliable value")
        self.pos += 1
        return self.checked(results[1])

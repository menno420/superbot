"""How many towers a Bloons question names ("10 041 despos", "five 420 farms").

Pure / stdlib-only.
"""

from __future__ import annotations

import re

# Word-number quantities players actually write ("five 0-2-4 dart monkeys").
QUANTITY_WORDS: dict[str, int] = {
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
    "fifteen": 15,
    "twenty": 20,
}

_QUANTITY_BEFORE_RE = re.compile(
    r"(?:\b(\d{1,4})|\b(" + "|".join(QUANTITY_WORDS) + r"))\s*[x×*]?\s*$",
    re.I,
)


def quantity_before(text: str, position: int) -> int | None:
    """The count immediately preceding ``position`` ("10 041", "five 024"), or None.

    Owner-corrected semantics (BUG-0003, 2026-06-11): "10 041 despos" means
    TEN 0-4-1 Desperados — quantity then crosspath — never the number 10,041
    (which players write without the space, and which the crosspath regex
    already rejects via its digit-adjacency guards).
    """
    match = _QUANTITY_BEFORE_RE.search(text[:position])
    if match is None:
        return None
    if match.group(1):
        value = int(match.group(1))
        return value if 0 < value <= 9999 else None
    return QUANTITY_WORDS[match.group(2).lower()]


__all__ = ["QUANTITY_WORDS", "quantity_before"]

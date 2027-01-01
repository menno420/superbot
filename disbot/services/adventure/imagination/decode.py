"""Reading what a model answered: exact shapes, bounded plain text, known words."""

from __future__ import annotations

import re
from collections.abc import Collection
from typing import Any

from services.adventure.imagination.contract import UNAVAILABLE, RefusalError

# Markup, control characters, zero-width and direction overrides.
_MARKUP = re.compile(
    r"[<>@#`*_~|\[\]\\\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2060-\u2069]",
)
_LINK = re.compile(r"://|www\.|discord\.gg|discord\.com/invite", re.IGNORECASE)

FAILED = "The AI's answer could not be used. Nothing changed; you can carry on by hand."


def bad() -> RefusalError:
    return RefusalError("malformed", FAILED, UNAVAILABLE)


def fields(value: Any, *names: str) -> dict[str, Any]:
    """An object with exactly these fields."""
    if not isinstance(value, dict) or set(value) != set(names):
        raise bad()
    return value


def text(value: Any, most: int, *, empty: bool = False) -> str:
    """Plain text that can't ping or link. Too long is refused, not cut."""
    if not isinstance(value, str) or len(value) > most:
        raise bad()
    # Clean first: taking markup out of "disc*ord.gg" makes the link.
    found = " ".join(_MARKUP.sub("", value).split())
    if _LINK.search(found) or (not found and not empty):
        raise bad()
    return found


def strip(value: str) -> str:
    """Somebody's own words, quoted back without markup, pings or links."""
    found = _MARKUP.sub("", value)
    while _LINK.search(found):  # taking one out can put another together
        found = _LINK.sub("", found)
    return found


def listing(value: Any, most: int) -> list[Any]:
    if not isinstance(value, list) or len(value) > most:
        raise bad()
    return value


def texts(value: Any, most: int, length: int) -> list[str]:
    return [text(v, length) for v in listing(value, most)]


def pick(value: Any, allowed: Collection[str]) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise bad()
    return value

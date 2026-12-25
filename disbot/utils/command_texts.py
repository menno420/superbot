"""What each command does, in plain words: ``!help``, the ``/`` menu and the website.

The texts live in ``data/json/command_texts.json``, keyed by the whole command name
(``ticket add``). A command without one falls back to its own docstring, so a new
command always has some help.
"""

from __future__ import annotations

import json
import logging
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

logger = logging.getLogger("bot.utils.command_texts")

TEXTS_FILE = (
    Path(__file__).resolve().parents[1] / "data" / "json" / "command_texts.json"
)

# Discord refuses the whole ``/`` menu when one description is longer.
SLASH_LIMIT = 100

# "!fish" inside a text, but not the "!" that ends a sentence.
_COMMAND_MARK = re.compile(r"!(?=[a-z])")


@lru_cache(maxsize=1)
def _load() -> dict[str, dict[str, str]]:
    try:
        loaded: dict[str, Any] = json.loads(TEXTS_FILE.read_text(encoding="utf-8"))
        return {key: dict(loaded[key]) for key in ("texts", "more", "slash")}
    except (OSError, ValueError, KeyError, TypeError):
        logger.exception("command_texts: could not read %s", TEXTS_FILE)
        return {"texts": {}, "more": {}, "slash": {}}


def command_text(command: Any, prefix: str = "!", *, details: bool = False) -> str:
    """The help text of ``command``; ``details`` adds its options and examples."""
    name = str(command.qualified_name)
    texts = _load()
    text = texts["texts"].get(name)
    if not text:
        return command.help or "No description."
    if details and name in texts["more"]:
        text = f"{text}\n\n{texts['more'][name]}"
    return _COMMAND_MARK.sub(lambda _: prefix, text)


def has_text(name: str) -> bool:
    """Whether ``name`` is a command for the public, with a plain text of its own."""
    return name in _load()["texts"]


def more_text(name: str) -> str | None:
    """The options and examples of a command, when it has any."""
    return _load()["more"].get(name)


def slash_text(name: str) -> str | None:
    """The ``/`` menu's text for a whole command name; ``None`` keeps its own."""
    texts = _load()
    text = texts["slash"].get(name) or texts["texts"].get(name)
    return text if text and len(text) <= SLASH_LIMIT else None


__all__ = [
    "SLASH_LIMIT",
    "TEXTS_FILE",
    "command_text",
    "has_text",
    "more_text",
    "slash_text",
]

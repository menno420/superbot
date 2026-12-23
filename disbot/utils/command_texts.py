"""What each command does, in plain words: ``!help`` and the website share them.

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

# "!fish" inside a text, but not the "!" that ends a sentence.
_COMMAND_MARK = re.compile(r"!(?=[a-z])")


@lru_cache(maxsize=1)
def _load() -> dict[str, dict[str, str]]:
    try:
        loaded: dict[str, Any] = json.loads(TEXTS_FILE.read_text(encoding="utf-8"))
        return {"texts": dict(loaded["texts"]), "more": dict(loaded["more"])}
    except (OSError, ValueError, KeyError, TypeError):
        logger.exception("command_texts: could not read %s", TEXTS_FILE)
        return {"texts": {}, "more": {}}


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


__all__ = ["TEXTS_FILE", "command_text"]

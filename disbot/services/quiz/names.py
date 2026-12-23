"""The names in a question in another language.

Questions write names in the language they come from (Óðinn). A file
``data/quiz/names/<topic>.json`` has the same names in other languages, and
members get those with a button. Only names change; the question stays the same.

Another language is one line in :data:`LANGUAGES` and its names in the file;
another topic is one file. A name without a translation stays as it is.
"""

from __future__ import annotations

import functools
import json
import logging
import re
from dataclasses import replace
from pathlib import Path

from services.quiz.questions import RoundQuestion

logger = logging.getLogger("bot.services.quiz")

DATA_ROOT = Path(__file__).resolve().parents[2] / "data" / "quiz" / "names"

LANGUAGES: dict[str, str] = {"en": "English"}


@functools.cache
def _names(topic: str, language: str) -> tuple[re.Pattern[str], dict[str, str]] | None:
    """What to look for and what to write instead; ``None`` without names."""
    path = DATA_ROOT / f"{topic}.json"
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))["names"]
        names = {
            name: other[language] for name, other in raw.items() if language in other
        }
    except Exception:  # noqa: BLE001 — the quiz works without them
        logger.exception("quiz: the names of %s could not be read", topic)
        return None
    if not names:
        return None
    # The longest first, so Miðgarðsormr is not read as something shorter.
    options = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    return re.compile(rf"(?<!\w)(?:{options})(?!\w)"), names


def translate(topic: str, text: str, language: str) -> str:
    """``text`` with its names in this language."""
    found = _names(topic, language)
    if found is None:
        return text
    pattern, names = found
    return pattern.sub(lambda match: names[match[0]], text)


def translated(question: RoundQuestion, language: str | None) -> RoundQuestion:
    """The same question, options in the same order, with these names."""
    if language is None:
        return question
    asked = question.question

    def _in(text: str) -> str:
        return translate(asked.topic, text, language)

    return replace(
        question,
        question=replace(
            asked,
            prompt=_in(asked.prompt),
            answer=_in(asked.answer),
            wrong=tuple(_in(text) for text in asked.wrong),
            why=_in(asked.why),
        ),
        options=tuple(_in(text) for text in question.options),
    )


def languages(question: RoundQuestion) -> list[str]:
    """The languages in which something on this question's screen changes."""
    return [
        language
        for language in LANGUAGES
        for other in [translated(question, language)]
        if other.question.prompt != question.question.prompt
        or other.options != question.options
    ]


__all__ = ["LANGUAGES", "languages", "translate", "translated"]

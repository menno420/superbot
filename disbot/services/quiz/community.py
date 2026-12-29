"""Quizzes that members of one server wrote: what they are and what fits.

A member supplies data only. Such a quiz is played by the same engine as every
other topic; its topic key is ``community:<number>``. Who may see and play it is
decided in :mod:`services.community_quiz_service`, always for one server.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass

from services.quiz.questions import MEDIUM, Question, problem

_PREFIX = "community:"
EMOJI = "✏️"

MAX_QUIZZES = 12  # kept by one server
MIN_QUESTIONS = 3  # to send a quiz to staff
MAX_QUESTIONS = 20
MAX_TITLE_LEN = 60
MAX_CHANNELS = 10

DRAFT, WAITING, APPROVED, REFUSED = "draft", "waiting", "approved", "refused"
STATUS_TEXT = {
    DRAFT: "📝 Not sent to staff",
    WAITING: "⏳ Waiting for staff",
    APPROVED: "✅ Approved",
    REFUSED: "❌ Refused",
}

# Titles for the screens, which draw without the database; filled on every read.
_titles: dict[str, str] = {}


@dataclass(frozen=True)
class Item:
    """One question as its maker wrote it."""

    id: int
    prompt: str
    answer: str
    wrong: tuple[str, ...]


@dataclass(frozen=True)
class Quiz:
    """One quiz of one server."""

    id: int
    guild_id: int
    author_id: int
    title: str
    status: str
    revision: int
    items: tuple[Item, ...] = ()
    count: int = 0  # questions, also when ``items`` were not read

    @property
    def key(self) -> str:
        return key_of(self.id)


def key_of(quiz_id: int) -> str:
    return f"{_PREFIX}{quiz_id}"


def is_community(topic: str) -> bool:
    return id_of(topic) is not None


def id_of(topic: str) -> int | None:
    number = topic.removeprefix(_PREFIX)
    if number == topic or not (number.isascii() and number.isdigit()):
        return None
    return int(number) if len(number) <= 18 else None


def remember(quiz: Quiz) -> None:
    _titles[quiz.key] = quiz.title


def title(topic: str) -> str:
    return _titles.get(topic, "Community quiz")


_MARKDOWN = re.compile(r"([\\`*_~|\[\]])")


def escape(text: str) -> str:
    """Member text as typed where Discord reads markdown: no hidden links."""
    return _MARKDOWN.sub(r"\\\1", text)


def as_markdown(topic: str, text: str) -> str:
    """``text`` of this topic, ready for a message or an embed (not for a button)."""
    return escape(text) if is_community(topic) else text


def question(quiz_id: int, item: Item) -> Question:
    """``item`` as the engine asks it. Medium, so every level includes it."""
    key = key_of(quiz_id)
    return Question(
        id=f"{key}:{item.id}",
        topic=key,
        kind="community",
        difficulty=MEDIUM,
        prompt=item.prompt,
        answer=item.answer,
        wrong=item.wrong,
    )


def why_not(prompt: str, answer: str, wrong: tuple[str, ...]) -> str | None:
    """Why this question cannot be asked, or ``None`` when it is fine."""
    return problem(question(0, Item(0, prompt, answer, wrong)))


def parse_channels(raw: object) -> tuple[int, ...]:
    """The chosen channels in a stored value; anything else is ignored."""
    return tuple(
        int(part)
        for part in (p.strip() for p in str(raw or "").split(","))
        if part.isascii() and part.isdigit()
    )


def check_channels(raw: object) -> None:
    if not isinstance(raw, str):
        raise ValueError("expected text")
    parts = [part.strip() for part in raw.split(",") if part.strip()]
    if not all(part.isascii() and part.isdigit() for part in parts):
        raise ValueError("expected channel numbers with commas between them")
    if len(parts) > MAX_CHANNELS:
        raise ValueError(f"at most {MAX_CHANNELS} channels")


def allowed_in(channels: Collection[int], channel: object) -> bool:
    """Whether community quizzes may be played here; a thread follows its parent."""
    return any(getattr(channel, name, None) in channels for name in ("id", "parent_id"))

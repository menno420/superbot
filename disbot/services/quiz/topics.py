"""Where quiz questions come from: one entry in :data:`TOPICS` per topic.

A topic is a name and a function that returns questions. Two kinds exist:

* a **pack**: questions written by hand in ``data/quiz/<name>.json``;
* a **generator**: questions made from facts the bot already has
  (:mod:`services.quiz.btd6_questions`, :mod:`services.quiz.limbus_questions`).
  They follow the data, so a game update changes the questions by itself.

To add a topic, add a file or a function and one line here. The game modes, the
menus and the settings pick it up from this table.
"""

from __future__ import annotations

import json
import logging
import random
from collections.abc import Callable, Iterable
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from pathlib import Path

from services.quiz import btd6_questions, community, limbus_questions
from services.quiz.questions import Question, RoundQuestion, draw, problem
from utils.scenes import DEFAULT as DEFAULT_SCENE

logger = logging.getLogger("bot.services.quiz")

DATA_ROOT = Path(__file__).resolve().parents[2] / "data" / "quiz"

MIXED = "mixed"
MIXED_LABEL = "Everything mixed"
MIXED_EMOJI = "🎲"


@dataclass(frozen=True)
class Topic:
    """One subject to play. ``version`` changes when its facts change."""

    key: str
    label: str
    emoji: str
    description: str
    build: Callable[[], Iterable[Question]]
    version: Callable[[], str] = lambda: "1"
    words: tuple[str, ...] = ()  # other names a member may type
    scene: str = DEFAULT_SCENE  # the background, a name in utils.scenes.SCENES


def _pack(key: str) -> Callable[[], Iterable[Question]]:
    def _build() -> Iterable[Question]:
        raw = json.loads((DATA_ROOT / f"{key}.json").read_text(encoding="utf-8"))
        for item in raw["questions"]:
            yield Question(
                id=f"{key}:{item['id']}",
                topic=key,
                kind=item["kind"],
                difficulty=item["difficulty"],
                prompt=item["prompt"],
                answer=item["answer"],
                wrong=tuple(item["wrong"]),
                why=item.get("why", ""),
            )

    return _build


TOPICS: dict[str, Topic] = {
    topic.key: topic
    for topic in (
        Topic(
            "general",
            "General knowledge",
            "🌍",
            "Space, animals, history, food and more",
            _pack("general"),
            words=("general", "trivia", "gk"),
            scene="questions",
        ),
        Topic(
            "norse",
            "Norse mythology",
            "⚡",
            "Gods, creatures, treasures and Ragnarök",
            _pack("norse"),
            words=("norse", "mythology", "myth", "viking", "vikings"),
            scene="aurora",
        ),
        Topic(
            "btd6",
            "Bloons TD 6",
            "🎈",
            "Towers, heroes, maps, bosses and prices",
            btd6_questions.build,
            btd6_questions.version,
            words=("btd6", "bloons", "btd"),
            scene="balloons",
        ),
        Topic(
            "limbus",
            "Limbus Company",
            "🌑",
            "Sinners and their books, Sins, E.G.O and combat",
            limbus_questions.build,
            words=("limbus", "project moon", "pm", "projectmoon"),
            scene="city",
        ),
    )
}

_cache: dict[str, tuple[str, tuple[Question, ...]]] = {}


def reset_cache() -> None:
    _cache.clear()


def questions_for(key: str) -> tuple[Question, ...]:
    """The topic's usable questions; empty when its data cannot be read.

    One broken topic must not take the others down, and one broken question
    must not take its topic down: both are logged and left out.
    """
    topic = TOPICS[key]
    try:
        version = topic.version()
        cached = _cache.get(key)
        if cached is not None and cached[0] == version:
            return cached[1]
        good: list[Question] = []
        seen: set[str] = set()
        for question in topic.build():
            reason = (
                "the id is used twice" if question.id in seen else problem(question)
            )
            if reason is not None:
                logger.warning("quiz: question %s left out: %s", question.id, reason)
                continue
            seen.add(question.id)
            good.append(question)
    except Exception:  # noqa: BLE001 — the other topics still work
        logger.exception("quiz: topic %s could not be loaded", key)
        return ()
    _cache[key] = (version, tuple(good))
    return _cache[key][1]


def label(key: str) -> str:
    """The topic as members see it, with its emoji."""
    if key == MIXED:
        return f"{MIXED_EMOJI} {MIXED_LABEL}"
    if community.is_community(key):
        return f"{community.EMOJI} {community.title(key)}"
    topic = TOPICS.get(key)
    return f"{topic.emoji} {topic.label}" if topic else key


def markdown_label(key: str) -> str:
    """:func:`label` for where Discord reads markdown."""
    return community.as_markdown(key, label(key))


def scene(key: str) -> str:
    """The background of a topic; the mix has its own."""
    topic = TOPICS.get(key)
    return topic.scene if topic else "questions"


def find(text: str) -> str | None:
    """The topic somebody means by ``text``."""
    wanted = " ".join(text.casefold().split())
    if wanted in {MIXED, "mix", "all", "everything", "random", MIXED_LABEL.casefold()}:
        return MIXED
    for topic in TOPICS.values():
        if wanted in {topic.key, topic.label.casefold(), *topic.words}:
            return topic.key
    return None


def draw_run(
    key: str,
    *,
    allowed: Iterable[str],
    difficulties: AbstractSet[int] | None = None,
    avoid: AbstractSet[str] = frozenset(),
    rng: random.Random | None = None,
) -> list[RoundQuestion]:
    """Every question for an endless run: all of ``key``, then topic after topic.

    The mix starts with everything there is, so nothing comes after it.
    """
    rng = rng or random.Random()  # noqa: S311 — a game, not a secret
    keys = list(allowed)
    rng.shuffle(keys)
    if key != MIXED:
        keys = [key, *(other for other in keys if other != key)]
    pools = [questions_for(each) for each in keys]
    if key == MIXED:
        pools = [tuple(question for pool in pools for question in pool)]
    return [
        question
        for pool in pools
        for question in draw(
            pool,
            len(pool),
            rng=rng,
            avoid=avoid,
            difficulties=difficulties,
        )
    ]


def draw_for(
    key: str,
    count: int,
    *,
    allowed: Iterable[str],
    difficulties: AbstractSet[int] | None = None,
    avoid: AbstractSet[str] = frozenset(),
    rng: random.Random | None = None,
) -> list[RoundQuestion]:
    """Questions for one match about ``key`` (or about every allowed topic)."""
    keys = list(allowed) if key == MIXED else [key]
    pool = [question for each in keys for question in questions_for(each)]
    return draw(
        pool,
        count,
        rng=rng or random.Random(),  # noqa: S311 — a game, not a secret
        avoid=avoid,
        difficulties=difficulties,
    )

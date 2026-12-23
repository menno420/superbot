"""What a quiz question is, and how a set of them is drawn for one match.

A :class:`Question` knows its answer and a list of wrong answers. Drawing turns
it into a :class:`RoundQuestion`: four options in random order. A match keeps
its drawn questions from start to end, so a data update never changes the right
answer of a quiz that is running.
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass

EASY, MEDIUM, HARD = 1, 2, 3
DIFFICULTIES: dict[int, str] = {EASY: "Easy", MEDIUM: "Medium", HARD: "Hard"}

OPTION_COUNT = 4
MAX_OPTION_LEN = 80  # a Discord button label
MAX_PROMPT_LEN = 400


@dataclass(frozen=True)
class Question:
    """One question, before its options are drawn.

    ``fact`` names what the question is really about. Two questions about the
    same fact (asked in both directions) never land in one quiz.
    """

    id: str
    topic: str
    kind: str
    difficulty: int
    prompt: str
    answer: str
    wrong: tuple[str, ...]
    why: str = ""
    fact: str = ""


@dataclass(frozen=True)
class RoundQuestion:
    """A question as it is asked: its options in a fixed order."""

    question: Question
    options: tuple[str, ...]
    correct: int


def problem(question: Question) -> str | None:
    """Why this question cannot be asked, or ``None`` when it is fine."""
    options = (question.answer, *question.wrong)
    folded = [option.casefold().strip() for option in options]
    if question.difficulty not in DIFFICULTIES:
        return "unknown difficulty"
    if not question.prompt or len(question.prompt) > MAX_PROMPT_LEN:
        return "the prompt is empty or too long"
    if any(not option for option in folded):
        return "an option is empty"
    if any(len(option) > MAX_OPTION_LEN for option in options):
        return "an option does not fit on a button"
    if len(set(folded)) != len(folded):
        return "two options are the same"
    if len(question.wrong) < OPTION_COUNT - 1:
        return "not enough wrong answers"
    return None


def deal(question: Question, rng: random.Random) -> RoundQuestion:
    """Pick three wrong answers and shuffle the options."""
    options = [question.answer, *rng.sample(question.wrong, OPTION_COUNT - 1)]
    rng.shuffle(options)
    return RoundQuestion(question, tuple(options), options.index(question.answer))


def draw(
    pool: Iterable[Question],
    count: int,
    *,
    rng: random.Random,
    avoid: AbstractSet[str] = frozenset(),
    difficulties: AbstractSet[int] | None = None,
) -> list[RoundQuestion]:
    """Draw up to ``count`` questions, spread over the topics and kinds.

    Taking turns between kinds keeps the 400 upgrade questions from drowning
    the seven about bosses. Questions in ``avoid`` (asked recently) are used
    only when the rest runs out.
    """
    wanted = [q for q in pool if difficulties is None or q.difficulty in difficulties]
    rng.shuffle(wanted)
    picked: list[Question] = []
    facts: set[str] = set()
    for batch in (
        [q for q in wanted if q.id not in avoid],
        [q for q in wanted if q.id in avoid],
    ):
        for question in _take_turns(batch, rng):
            if len(picked) == count:
                break
            fact = question.fact or question.id
            if fact not in facts:
                facts.add(fact)
                picked.append(question)
    return [deal(question, rng) for question in picked]


def _take_turns(
    questions: Sequence[Question], rng: random.Random
) -> Iterable[Question]:
    """One question per topic in turn, and within a topic one per kind in turn."""
    topics: dict[str, dict[str, list[Question]]] = {}
    for question in questions:
        topics.setdefault(question.topic, {}).setdefault(question.kind, []).append(
            question,
        )
    queues = {topic: _kinds_in_turn(kinds, rng) for topic, kinds in topics.items()}
    while queues:
        order = list(queues)
        rng.shuffle(order)
        for topic in order:
            queue = queues[topic]
            yield queue.pop()
            if not queue:
                del queues[topic]


def _kinds_in_turn(
    kinds: dict[str, list[Question]], rng: random.Random
) -> list[Question]:
    ordered: list[Question] = []
    left = {kind: list(questions) for kind, questions in kinds.items()}
    while left:
        order = list(left)
        rng.shuffle(order)
        for kind in order:
            ordered.append(left[kind].pop())
            if not left[kind]:
                del left[kind]
    ordered.reverse()  # the caller pops from the end
    return ordered

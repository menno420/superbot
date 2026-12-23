"""The names in other languages: complete, and never a hint."""

from __future__ import annotations

import json
import re

import pytest

from services.quiz import names, topics
from services.quiz.questions import RoundQuestion, problem

# ruff: noqa: S101

FILES = sorted(names.DATA_ROOT.glob("*.json"))
_FOREIGN = re.compile(r"[^\W\d_]*[^\x00-\x7f\W][\w-]*")


def _round(question) -> RoundQuestion:
    return RoundQuestion(question, (question.answer, *question.wrong), 0)


def test_there_are_names_for_a_topic_that_exists():
    assert FILES
    assert {path.stem for path in FILES} <= set(topics.TOPICS)


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
@pytest.mark.parametrize("language", names.LANGUAGES)
def test_every_question_still_works_with_the_other_names(path, language):
    written = json.loads(path.read_text(encoding="utf-8"))["names"]
    used = " ".join(
        " ".join((q.prompt, q.answer, q.why, *q.wrong))
        for q in topics.questions_for(path.stem)
    )
    assert [name for name in written if name not in used] == []
    for question in topics.questions_for(path.stem):
        other = names.translated(_round(question), language).question
        assert problem(other) is None, question.id
        assert other.id == question.id
        shown = " ".join((other.prompt, other.answer, other.why, *other.wrong))
        assert _FOREIGN.findall(shown) == [], question.id
        # A name must not give the answer away.
        if question.answer.casefold() not in question.prompt.casefold():
            assert other.answer.casefold() not in other.prompt.casefold(), question.id


def test_only_whole_names_change():
    assert names.translate("norse", "Þórr's hammer", "en") == "Thor's hammer"
    assert names.translate("norse", "Útgarða-Loki", "en") == "Utgarda-Loki"
    assert names.translate("norse", "Véarr", "en") == "Véarr"
    assert names.translate("general", "Þórr", "en") == "Þórr"


def test_a_question_without_such_names_offers_no_language():
    questions = topics.questions_for("norse")
    plain = next(q for q in topics.questions_for("general"))
    assert names.languages(_round(plain)) == []
    assert any(names.languages(_round(q)) == ["en"] for q in questions)

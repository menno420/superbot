"""Quiz questions: every topic's questions hold up, and a draw is fair."""

from __future__ import annotations

import json
import random
from unittest.mock import patch

import pytest

from services.quiz import levels, topics
from services.quiz.questions import OPTION_COUNT, Question, draw, problem

# ruff: noqa: S101


@pytest.fixture(autouse=True)
def _fresh_cache():
    topics.reset_cache()
    yield
    topics.reset_cache()


def _question(n: int, **overrides) -> Question:
    base = dict(
        id=f"q{n}",
        topic="t",
        kind="k",
        difficulty=1,
        prompt=f"Question {n}?",
        answer="right",
        wrong=("a", "b", "c", "d"),
    )
    base.update(overrides)
    return Question(**base)


# ------------------------------------------------------------- the real topics


@pytest.mark.parametrize("key", list(topics.TOPICS))
def test_no_question_of_a_topic_is_left_out(key):
    """A question that is dropped at runtime is a mistake in its source."""
    built = list(topics.TOPICS[key].build())
    assert [(q.id, problem(q)) for q in built if problem(q)] == []
    assert len({q.id for q in built}) == len(built)
    assert len(topics.questions_for(key)) == len(built) >= 40


@pytest.mark.parametrize("key", list(topics.TOPICS))
def test_every_topic_can_fill_a_long_quiz(key):
    drawn = topics.draw_for(key, 23, allowed=topics.TOPICS, rng=random.Random(1))
    assert len(drawn) == 23


@pytest.mark.parametrize("key", list(topics.TOPICS))
def test_a_prompt_does_not_contain_its_answer(key):
    """The Limbus writers' books and the like may; a bare name may not."""
    for question in topics.questions_for(key):
        if question.kind in {"sources", "author", "family"}:
            continue
        assert question.answer.casefold() not in question.prompt.casefold(), question.id


def test_bloons_answers_come_from_the_game_data():
    from services import btd6_data_service as data

    towers = {t.canonical: t for t in data.get_dataset().towers}
    checked = 0
    for question in topics.questions_for("btd6"):
        if question.kind != "upgrade":
            continue
        upgrade = question.prompt.split("**")[1]
        owners = [
            name
            for name, tower in towers.items()
            if any(upgrade in names for names in tower.upgrade_paths.values())
        ]
        assert owners == [question.answer]
        assert not set(question.wrong) & set(owners)
        checked += 1
    assert checked > 200


def test_bloons_price_questions_have_one_clear_answer():
    from services import btd6_data_service as data

    price: dict[str, int] = {}
    for tower in data.get_dataset().towers:
        for path, names in tower.upgrade_paths.items():
            price[names[4]] = tower.upgrade_costs[path][4]
    asked = [q for q in topics.questions_for("btd6") if q.kind == "price"]
    assert asked
    for question in asked:
        assert max(price[w] for w in question.wrong) <= 0.8 * price[question.answer]


def test_new_game_data_gives_new_questions():
    first = topics.questions_for("btd6")
    assert topics.questions_for("btd6") is first  # built once
    with patch.object(topics.btd6_questions.data, "get_dataset") as get:
        real = topics.btd6_questions.data.BTD6DataSet("2.0", "99.0")
        get.return_value = real
        fake = topics.Topic("btd6", "B", "🎈", "", lambda: [_question(1)], lambda: "99")
        with patch.dict(topics.TOPICS, {"btd6": fake}):
            assert [q.id for q in topics.questions_for("btd6")] == ["q1"]


def test_a_broken_topic_is_empty_and_a_broken_question_is_skipped():
    def _explode():
        raise OSError("gone")

    broken = topics.Topic("general", "G", "🌍", "", _explode)
    with patch.dict(topics.TOPICS, {"general": broken}):
        assert topics.questions_for("general") == ()
    mixed = topics.Topic(
        "general",
        "G",
        "🌍",
        "",
        lambda: [_question(1), _question(1), _question(2, wrong=("a", "b"))],
    )
    with patch.dict(topics.TOPICS, {"general": mixed}):
        assert [q.id for q in topics.questions_for("general")] == ["q1"]


def test_packs_are_tidy():
    for path in topics.DATA_ROOT.glob("*.json"):
        assert path.stem in topics.TOPICS
        raw = json.loads(path.read_text(encoding="utf-8"))
        for item in raw["questions"]:
            assert item["prompt"].endswith("?"), item["id"]
            assert item["why"].endswith("."), item["id"]


@pytest.mark.parametrize(
    ("text", "key"),
    [
        ("Bloons", "btd6"),
        ("norse  mythology", "norse"),
        ("PM", "limbus"),
        ("everything", "mixed"),
        ("trivia", "general"),
        ("cooking", None),
    ],
)
def test_find_understands_what_members_type(text, key):
    assert topics.find(text) == key


# -------------------------------------------------------------------- the draw


def test_options_hold_the_answer_once_and_move_around():
    rng = random.Random(3)
    places = set()
    for _ in range(60):
        (drawn,) = draw([_question(1)], 1, rng=rng)
        assert len(set(drawn.options)) == OPTION_COUNT
        assert drawn.options[drawn.correct] == "right"
        places.add(drawn.correct)
    assert places == {0, 1, 2, 3}


def test_a_big_kind_does_not_drown_a_small_one():
    pool = [_question(n) for n in range(300)]
    pool += [_question(1000 + n, kind="rare") for n in range(5)]
    drawn = draw(pool, 10, rng=random.Random(1))
    assert sum(q.question.kind == "rare" for q in drawn) == 5


def test_recent_questions_come_back_only_when_the_rest_runs_out():
    pool = [_question(n) for n in range(6)]
    avoid = {"q0", "q1", "q2"}
    fresh = draw(pool, 3, rng=random.Random(1), avoid=avoid)
    assert {q.question.id for q in fresh} == {"q3", "q4", "q5"}
    assert len(draw(pool, 6, rng=random.Random(1), avoid=avoid)) == 6


def test_one_fact_is_asked_once_per_quiz():
    pool = [_question(n, fact="same") for n in range(5)] + [_question(9)]
    assert len(draw(pool, 6, rng=random.Random(1))) == 2


def test_difficulty_is_respected():
    pool = [_question(n, difficulty=1 + n % 3) for n in range(9)]
    drawn = draw(pool, 9, rng=random.Random(1), difficulties={3})
    assert [q.question.difficulty for q in drawn] == [3, 3, 3]


@pytest.mark.parametrize("start", ["norse", topics.MIXED])
def test_an_endless_run_has_every_question_topic_after_topic(start):
    keys = ["general", "norse", "limbus"]
    level = levels.EASY
    drawn = topics.draw_run(
        start, allowed=keys, difficulties=level.difficulties, rng=random.Random(3)
    )
    ids = [q.question.id for q in drawn]
    assert len(set(ids)) == len(ids) > 100
    assert {q.question.difficulty for q in drawn} == {1, 2}
    order = [q.question.topic for q in drawn]
    changes = sum(a != b for a, b in zip(order, order[1:], strict=False))
    if start == topics.MIXED:
        assert changes > 20
    else:
        assert order[0] == "norse" and changes == 2

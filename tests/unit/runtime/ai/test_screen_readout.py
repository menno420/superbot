"""Regression from Harbor QA: the visible label was not a game fact lookup."""

from __future__ import annotations

import pytest

from core.runtime.ai.contracts import AITask
from services import ai_task_router as router
from tests.unit.runtime.ai.test_natural_language_stage import _real_router_classify
from tests.unit.runtime.ai.test_picture_answers import (
    _make_response,
    _with_picture,
    chat,  # noqa: F401
    stub_services,  # noqa: F401
)

# ruff: noqa: S101, F811

QUESTION = "What is this? Read the wave, coins and seed and tell me which tower is highlighted."


@pytest.mark.parametrize(
    "question",
    [
        QUESTION,
        "What colour is the selected hero?",
        "Welke tower is gemarkeerd?",
        "Read the round number",
        "Can you read the selected tower name?",
        "Can you see the tower in the screenshot?",
        "What does the highlighted tower say?",
        "Which hero is selected?",
    ],
)
def test_generic_labels_only_change_route_with_pixels(question):
    routed = router.classify(question)
    assert routed.task is AITask.BTD6_ANSWER
    assert router.with_picture(routed, question).task is AITask.GENERAL_NL_ANSWER


@pytest.mark.parametrize(
    "question",
    [
        "Which tower should I use?",
        "What is the range of the selected tower?",
        "When will the selected tower attack?",
        "Read the attack speed for this tower",
        "What is the selected hero good against?",
        "Welke tower is gemarkeerd en wat is het bereik?",
        "What does this highlighted tower cost?",
        "Read the BTD6 round number",
        "What colour is the dart monkey tower?",
        "What is the best selected hero?",
        "Read this tower and explain how to upgrade it",
        "What is shown on round 63 in CHIMPS?",
    ],
)
def test_game_facts_keep_their_verifier(question):
    routed = router.classify(question)
    assert routed.task is AITask.BTD6_ANSWER
    assert router.with_picture(routed, question) is routed


@pytest.mark.parametrize(
    "question",
    [
        "Look again. What colour is the background in that picture?",
        "Draw this with a green background and blue hat",
        "What is in the foreground on the left?",
    ],
)
def test_visual_words_do_not_invent_a_round(question):
    assert router.classify(question).task is AITask.GENERAL_NL_ANSWER
    assert (
        router.classify(question + " What comes on round 63?").task
        is AITask.BTD6_ANSWER
    )


def test_strategy_and_non_game_routes_stay_put():
    for routed in (
        router.classify(QUESTION, channel_is_strategy_intake=True),
        router.classify("Hello"),
        router.classify("Limbus Company"),
    ):
        assert router.with_picture(routed, QUESTION) is routed


async def test_visible_numbers_survive_the_real_stage(chat, monkeypatch):
    monkeypatch.setattr(router, "classify", _real_router_classify)
    message = _with_picture(QUESTION)
    answer = "Wave 17/46, 1847 coins, seed T9K7. Vine is highlighted."
    (request,) = await chat(message, _make_response(text=answer))
    assert request.images
    assert request.context.task is AITask.GENERAL_NL_ANSWER
    assert "Read visible labels" in request.system_prompt
    assert "answer only the details requested" in request.system_prompt
    assert "missing or unreadable" in request.system_prompt
    assert "T9K7" in message.channel.send.await_args.args[0]

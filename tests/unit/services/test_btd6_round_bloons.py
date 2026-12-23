"""Which rounds have a Bloon and what a round sends, against the raw round data."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from services import ai_task_router, btd6_data_service
from services.btd6_context_service import (
    _render_fixture_bloon,
    deterministic_btd6_list_reply,
)

# ruff: noqa: S101

_RAW = json.loads(
    (Path(__file__).parents[3] / "disbot" / "data" / "btd6" / "rounds.json").read_text(
        encoding="utf-8"
    ),
)["rounds"]


def _with(bloon: str, *modifiers: str) -> list[int]:
    return [
        row["round"]
        for row in _RAW
        if any(
            group["bloon_id"] == bloon and set(modifiers) <= set(group["modifiers"])
            for group in row["groups"]
        )
    ]


@pytest.mark.parametrize(
    ("question", "rounds"),
    [
        ("which rounds have camo leads", _with("lead", "camo")),
        ("what round is the first camo lead", _with("lead", "camo")),
        ("what round is the first bfb", _with("bfb")),
        ("when does the first ddt come", _with("ddt")),
        ("what round is the first bad", _with("bad")),
        ("which rounds have fortified ceramics", _with("ceramic", "fortified")),
    ],
)
def test_first_round_of_a_bloon(question: str, rounds: list[int]) -> None:
    assert ai_task_router.classify(question).task.value == "btd6.answer"
    reply = deterministic_btd6_list_reply(question) or ""
    assert f"**round {rounds[0]}**" in reply.splitlines()[0]


def test_camo_leads_are_on_59_90_and_95() -> None:
    reply = deterministic_btd6_list_reply("which rounds have camo leads") or ""
    assert "**rounds 59, 90 and 95**" in reply


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("what bloons are on round 40", "**1 MOAB**"),
        ("whats in round 100", "**1 BAD**"),
        ("how many ceramics on r63", "**122 Ceramic Bloons**"),
        ("does round 59 have camo leads", "**50 Camo Lead Bloons**"),
        ("are there camos on round 40", "**no Camo Bloons**"),
        ("round 63 bloons", "**75 Lead Bloons**"),
        ("which rounds between 40 and 60 have ceramics", "From round 40 to 60"),
        ("what spawns on r76 abr", "**10 BFBs**"),
    ],
)
def test_what_a_round_sends(question: str, expected: str) -> None:
    assert expected in (deterministic_btd6_list_reply(question) or "")


@pytest.mark.parametrize(
    "question",
    [
        "how do i beat round 63",
        "which tower is best for round 63",
        "which rounds are bad",
    ],
)
def test_advice_stays_with_the_model(question: str) -> None:
    assert deterministic_btd6_list_reply(question) is None


def test_ordinary_talk_stays_ordinary() -> None:
    task = ai_task_router.classify("can you lead the second half of the quiz").task
    assert task.value != "btd6.answer"


def test_the_facts_no_longer_put_the_first_bfb_on_round_100() -> None:
    facts = " ".join(_render_fixture_bloon(btd6_data_service.get_bloon("bfb")))
    assert "first sent on round 60" in facts
    assert "appears on round 100" not in facts

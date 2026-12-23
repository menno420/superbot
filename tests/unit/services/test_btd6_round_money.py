"""Money from one round to another, against an own sum of the raw round data."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services import ai_task_router
from services.btd6_context_service import deterministic_btd6_list_reply

# ruff: noqa: S101

_DATA = Path(__file__).parents[3] / "disbot" / "data" / "btd6"


def _rows(name: str) -> dict[int, dict]:
    raw = json.loads((_DATA / name).read_text(encoding="utf-8"))
    return {row["round"]: row for row in raw["rounds"]}


_ROUNDS, _ABR = _rows("rounds.json"), _rows("abr_rounds.json")


def _cash(low: int, high: int, rows: dict[int, dict] = _ROUNDS) -> float:
    return sum(rows[number]["cash"] for number in range(low, high + 1))


@pytest.mark.parametrize(
    ("question", "amount"),
    [
        ("how much money do you make from round 40 to 60", _cash(40, 60)),
        ("money gained from r1 to r40", _cash(1, 40)),
        ("r50-80 money", _cash(50, 80)),
        ("how much cash r60→r80", _cash(60, 80)),
        ("how much money rounds 81 till 100", _cash(81, 100)),
        ("total cash earned in rounds 1 through 100", _cash(1, 100)),
        ("cash from r60 to r40", _cash(40, 60)),
        ("how much money in abr r3 to r100", _cash(3, 100, _ABR)),
        ("how much money from r40 to r60 on half cash", _cash(40, 60) / 2),
        ("cash from round 40 to 60 with double cash", _cash(40, 60) * 2),
        ("money from r1 to r100 in chimps", _cash(6, 100)),
        ("total money by round 80", 650 + _cash(1, 80)),
        ("how much money do i have after round 30 in impoppable", 650 + _cash(6, 30)),
        ("how much money do i have before round 40", 650 + _cash(1, 39)),
        ("how much does r95 give", _cash(95, 95)),
        (
            "i had $5,000 at the end of round 53, how much money on round 70",
            5000 + _cash(54, 70),
        ),
    ],
)
def test_the_asked_amount_is_the_bold_one(question: str, amount: float) -> None:
    assert ai_task_router.classify(question).task.value == "btd6.answer"
    reply = deterministic_btd6_list_reply(question)
    assert reply is not None
    bold = [
        float(number.replace(",", ""))
        for part in re.findall(r"\*\*(.+?)\*\*", reply)
        for number in re.findall(r"\$(\d[\d,]*)", part)
    ]
    assert any(abs(number - amount) <= 1 for number in bold), reply


@pytest.mark.parametrize(
    "question",
    [
        "how much money does a 420 farm make from r40 to r60",
        "how much money does benjamin make by round 40",
        "how much rbe from round 40 to 60",
        "which gives more money r40-60 or r60-80",
        "what bloons are on round 40",
    ],
)
def test_other_questions_keep_their_own_answer(question: str) -> None:
    from services.btd6_context_service import deterministic_round_money_reply

    assert deterministic_round_money_reply(question) is None


def test_unknown_rounds_and_deflation_are_said_plainly() -> None:
    assert "up to round" not in (
        deterministic_btd6_list_reply("money from round 140 to 150") or ""
    )
    assert "rounds 1 to 140" in (
        deterministic_btd6_list_reply("money from round 140 to 150") or ""
    )
    assert "no money at all" in (
        deterministic_btd6_list_reply("how much money from r31 to r60 in deflation")
        or ""
    )


def test_afford_reads_the_upgrade_not_a_price() -> None:
    yes = deterministic_btd6_list_reply("can i afford a 050 boat by round 60") or ""
    assert "Yes" in yes and "$35,250" in yes and "$55,134" in yes
    no = deterministic_btd6_list_reply("can i afford a 050 boat by round 40") or ""
    assert "short" in no and "by the end of round" in no


def test_xp_of_a_stretch_of_rounds_is_the_sum() -> None:
    from services import btd6_data_service

    total = sum(btd6_data_service.round_base_xp(n) for n in range(40, 61))
    reply = deterministic_btd6_list_reply("how much xp from round 40 to 60") or ""
    assert f"{total:,}" in reply


@pytest.mark.parametrize("rows", [_ROUNDS, _ABR], ids=["default", "abr"])
def test_round_descriptions_only_name_bloons_of_that_round(
    rows: dict[int, dict],
) -> None:
    kinds = "moab bfb zomg ddt bad ceramic lead purple rainbow zebra pink".split()
    for number, row in rows.items():
        there = {group["bloon_id"] for group in row["groups"]}
        text = f"{row.get('summary') or ''} {' '.join(row.get('common_threats') or [])}"
        named = {kind for kind in kinds if re.search(rf"\b{kind}s?\b", text, re.I)}
        assert named <= there, (number, named - there)

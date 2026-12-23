"""What a Banana Farm makes: the sums, the questions they answer, and the routing."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_DISBOT = Path(__file__).parents[3] / "disbot"
if str(_DISBOT) not in sys.path:
    sys.path.insert(0, str(_DISBOT))

from core.runtime.ai.contracts import AITask  # noqa: E402
from services import ai_task_router, btd6_stats_service  # noqa: E402
from services import btd6_farm_income_service as farm  # noqa: E402


@pytest.mark.parametrize(
    ("code", "per_round"),
    [
        ("000", 80),  # an outside source gives the same
        ("100", 120),
        ("200", 160),
        ("020", 100),
        ("300", 320),
        ("320", 400),
        ("400", 1500),  # an outside source gives the same
        ("420", 1875),
        ("500", 6000),
        ("520", 7500),
        ("030", 225),
        ("230", 325),
        ("003", 320),
        ("203", 400),
        ("204", 1400),
        ("005", 5120),
        ("205", 5400),
        ("025", 5400),  # Valuable Bananas leaves the flat $4,000 alone
    ],
)
def test_income_per_round(code: str, per_round: int) -> None:
    income = farm.income_for(code)
    assert income is not None
    assert income.per_round == per_round


def test_every_farm_the_game_allows_has_an_income() -> None:
    stats = btd6_stats_service.get_tower_stats("banana_farm")
    assert stats is not None
    assert len(stats.tiers) == 64
    assert all(farm.income_for(code).per_round >= 80 for code in stats.tiers)


def test_bank_interest_counts_the_rounds_own_income() -> None:
    bank = farm.income_for("030")
    # An outside source: a bank emptied every round gives $259.
    assert round(bank.per_round * (1 + bank.bank_interest)) == 259
    held = 0.0
    for _ in range(bank.rounds_to_fill() - 1):
        held = (held + 225) * 1.15
    assert held < 7000 <= (held + 225) * 1.15


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("how much money does a banana farm make", "**$80 per round**"),
        ("how much money does a 420 farm make", "**$1,875 per round**"),
        ("How much does a banana central make per round", "**$6,000 per round**"),
        ("how much do five 420 farms make per round", "**$9,375 per round**"),
        ("how much does brf with valuable bananas make", "**$1,875 per round**"),
        ("how much does monkey wall street make per round", "**$5,120 per round**"),
        ("how much does a 0-3-0 bank make per round", "**$225 per round**"),
        ("how much does a 2-0-3 farm earn from round 20 to 50", "**$12,400** (31"),
        ("when does a 3-2-0 farm pay for itself on hard", "Hard and pays"),
        ("how much money do farms make in chimps", "**nothing**"),
        ("how much does a 520 farm make in half cash", "**$3,750 per round**"),
        ("what farm upgrade makes the most money", "**5-2-0**: $7,500"),
        ("320 to 420 farm when does it pay back", "adds $1,475 per round"),
        # "round 100" is a round, not the 1-0-0 farm.
        ("how much money does a farm make by round 100", "**$80 per round**"),
    ],
)
def test_farm_questions_get_the_finished_answer(question: str, expected: str) -> None:
    reply = farm.income_reply(question)
    assert reply is not None
    assert expected in reply
    assert len(reply) < 1900
    assert ai_task_router.classify(question).task is AITask.BTD6_ANSWER


@pytest.mark.parametrize(
    "question",
    [
        "how much money does a banana farm cost",
        "should i buy a 420 farm or a 520, how much does it make",
        "how much does a 2-0-4 buccaneer make per round",
        "list all the ways you can increase your farm income",
        "how much money does my bank make",
        "what does the banana farmer power do",
        "how much money does benjamin make",
    ],
)
def test_other_questions_are_left_alone(question: str) -> None:
    assert farm.income_reply(question) is None


def test_the_model_gets_every_total_uncut() -> None:
    facts = farm.income_facts()
    assert all(len(fact) <= 240 for fact in facts)
    joined = " ".join(facts)
    for text in ("4-2-0 $1,875", "5-2-0 $7,500", "2-0-4 $1,400", "0-0-0 $80"):
        assert text in joined

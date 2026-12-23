"""Fixed answers added after the live test of 2026-12-23.

Each question here was answered wrong, or refused, by the live bot that day.
"""

from __future__ import annotations

import pytest

from services import btd6_context_service as context


def _reply(question: str) -> str:
    reply = context.deterministic_btd6_list_reply(question)
    assert reply is not None, question
    return reply


@pytest.mark.parametrize(
    ("question", "parts"),
    [
        ("420 sniper cost", ("4-2-0 Sniper Monkey", "$11,200", "Hard $12,100")),
        (
            "price of 050 boat on hard",
            ("0-5-0 Monkey Buccaneer", "**$38,065** on Hard"),
        ),
        ("how much do 3 204 ninjas cost", ("**3** ×", "$27,300", "$9,100 each")),
        ("what is the range of a sniper", ("any Bloon on the map",)),
        ("range of a 0-2-0 tack", ("30.82", "Without upgrades it is 23")),
        ("how much dps does a 0-2-5 tack zone do", ("**143 damage per second**", "maximum")),
        ("sniper dps", ("**1.3 damage per second**",)),  # 2 / 1.59
        ("alchemist dps", ("can't give a DPS figure",)),
        ("most expensive upgrade in btd6", ("**True Sun God**", "$500,000")),
        ("cheapest tier 5", ("**Monkeyopolis**", "$5,000")),
        ("most expensive ninja upgrade", ("**Master Bomber**", "$40,000")),
        ("which farm is best", ("Monkey Bank", "11 rounds", "$7,500")),
        ("what is half cash", ("**Half Cash**", "halved")),
        ("<@123> what is chimps", ("**CHIMPS**", "no Continues")),
        ("how much cash on round 40", ("Round 40", "$521", "$17,506")),
    ],
)
def test_live_misses_have_a_fixed_answer(question: str, parts: tuple[str, ...]) -> None:
    reply = _reply(question)
    for part in parts:
        assert part in reply, reply


def test_a_price_answer_never_uses_another_crosspath() -> None:
    """The live bot priced a 0-0-4 when asked for a 4-2-0."""
    assert "0-0-4" not in _reply("420 sniper cost")


@pytest.mark.parametrize(
    "question",
    [
        "is 420 or 402 sniper cheaper",
        "should i buy a 420 sniper",
        "how much does it cost to upgrade a 320 farm to 420",
        "how much damage does a 5-0-2 dart do",
        "how much money does benjamin make",
        "what is hard",
        "what is a ddt",
        "which tower has the best range",
        "best farm for chimps",
        "what does the ninja do in chimps",
    ],
)
def test_other_questions_are_left_alone(question: str) -> None:
    assert context.deterministic_btd6_list_reply(question) is None


def test_farm_money_by_a_round_stays_a_farm_question() -> None:
    assert "$1,875" in _reply("how much money does a 420 farm make by round 40")

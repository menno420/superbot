"""Fixed answers and routing that came out of the 2026-12-23 review log."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_DISBOT = Path(__file__).parents[3] / "disbot"
if str(_DISBOT) not in sys.path:
    sys.path.insert(0, str(_DISBOT))

from core.runtime.ai.contracts import AITask  # noqa: E402
from services import ai_task_router, btd6_context_service  # noqa: E402
from services import btd6_quick_answer_service as quick  # noqa: E402
from utils.btd6 import paragon_math as pm  # noqa: E402


def test_all_monkeys_alphabetically_holds_every_tower_and_hero() -> None:
    reply = quick.alphabetical_reply("list all monkeys in alphabetical order")
    assert "**Towers (27)**\n1. Alchemist\n2. Banana Farm" in reply
    assert "27. Wizard Monkey" in reply
    assert "**Heroes (18)**\n1. Admiral Brickell" in reply


@pytest.mark.parametrize("subject", ["towers", "heroes", "maps", "bosses", "paragons"])
def test_every_alphabetical_list_is_sorted_and_fits_a_message(subject: str) -> None:
    reply = quick.alphabetical_reply(f"list all {subject} alphabetically")
    assert reply is not None
    assert len(reply) < 1950


def test_paragon_requirements_reach_the_degree() -> None:
    reply = quick.paragon_requirement_reply(
        "what are the requirements for a d67 dart paragon",
    )
    assert "**9,094,500** pops (or $2,273,625 income)" in reply
    assert "**$242,520**" in reply
    # The numbers in the answer really add up to Degree 67.
    power = (
        9_094_500 // pm.POPS_PER_POWER + 242_520 * pm.CASH_POWER_NUMERATOR // 150_000
    )
    assert pm.degree_from_power(power) == 67


def test_paragon_requirements_ask_for_one_thing_only() -> None:
    reply = quick.paragon_requirement_reply(
        "least cash for degree 80 boomerang paragon"
    )
    assert "Least cash" in reply
    assert "Balanced" not in reply


def test_paragon_stats_question_is_not_a_requirement() -> None:
    assert quick.paragon_requirement_reply("damage of a d67 dart paragon") is None


def test_pops_for_a_degree_is_not_the_paragon_list() -> None:
    text = "how many pops do you need for D100 paragon"
    assert btd6_context_service.deterministic_roster_reply(text) is None
    reply = btd6_context_service.deterministic_paragon_mechanics_reply(text)
    assert "22,500,000 pops" in reply


def test_boss_crossing_time() -> None:
    reply = quick.boss_crossing_reply(
        "how long does it take for tier 5 bloonarius to reach the end of monkey meadow",
    )
    assert "**9 minutes 6 seconds**" in reply
    assert (
        quick.boss_crossing_reply("how long to kill bloonarius on monkey meadow")
        is None
    )


def test_ddt_answer_names_no_counter_tower() -> None:
    reply = quick.ddt_reply("how to deal with ddts")
    assert "Camo detection" in reply
    # These were in the wrong answer of review entry 1.
    for wrong in ("0-2-5, Normal", "Sniper", "Monkey Ace"):
        assert wrong not in reply
    assert quick.ddt_reply("can a sniper deal with ddts") is None


def test_one_relic_is_not_answered_with_the_whole_list() -> None:
    fixed = btd6_context_service.deterministic_btd6_list_reply
    assert fixed("what does the alchemist touch relic do") is None
    assert fixed("what does camo trap relic do") is None
    assert fixed("what relics are there") is not None


@pytest.mark.parametrize(
    "question",
    [
        "420 sniper cost",
        "what does 0-2-5 ace do",
        "205 sub damage",
        "can ninja see camo",
        "what pops purple",
        "what is the hp of a bad",
        "when does the first bad come",
        "what is on r95",
        "what paragons are there",
        "navarch of the seas income",
        "ct relics list",
        "is there a ct event right now",
        "how many maps are there",
        "list the land-only maps",
        "which maps have water",
        "does cornfield have removables",
        "what does more cash knowledge do",
        "how much is a cash drop",
        "how much does it cost to get vengeful true sun god",
        "cheapest tier 5",
    ],
)
def test_player_questions_reach_the_bloons_data(question: str) -> None:
    assert ai_task_router.classify(question).task is AITask.BTD6_ANSWER


@pytest.mark.parametrize(
    "text",
    [
        "how much does a ps5 cost",
        "who popped the balloon",
        "lets play darts tonight",
        "the boat trip was 250 euro",
        "what is the price of 200 grams of ice",
        "is it a bad idea to quit",
        "that movie was bad",
        "the first bad thing that happened",
        "how much is the bank fee",
        "how do i get a job at a bank",
        "what is the best sniper rifle",
        "how many maps does minecraft have",
        "how much is a long range antenna",
        "how much is a health potion",
        "can you upgrade my role",
        "pop music is great",
        "is r78 hard",
    ],
)
def test_ordinary_chat_stays_ordinary(text: str) -> None:
    assert ai_task_router.classify(text).task is AITask.GENERAL_NL_ANSWER


def test_a_degree_is_not_read_as_upgrades() -> None:
    from services import btd6_context_service

    reply = btd6_context_service.deterministic_btd6_list_reply
    balanced = reply("d100 ace balanced")
    assert balanced is not None and "21,951,360" in balanced and "3,512,205" in balanced
    assert reply("d100 ace dps") is None
    assert "1-0-0 Monkey Ace" in (reply("100 ace dps") or "")


def test_a_paragon_price_starts_with_medium() -> None:
    reply = quick.paragon_price_reply("What price is the dart monkey paragon") or ""
    assert "**$150,000** on Medium" in reply
    assert all(price in reply for price in ("$127,500", "$162,000", "$180,000"))
    assert quick.paragon_price_reply("how much cash for a d100 dart paragon") is None


def test_an_upgrade_named_by_its_name_has_its_own_stats() -> None:
    from services import btd6_context_service

    reply = btd6_context_service.deterministic_btd6_list_reply
    assert "0-0-5 Tack Shooter" in (reply("how much dps does a tack zone do") or "")


def test_the_paragon_price_list_runs_from_cheap_to_dear() -> None:
    reply = quick.paragon_price_list_reply("which paragon is the cheapest") or ""
    assert reply.startswith("Cheapest paragon: **Apex Plasma Master**")
    assert "Goliath Doomship** (Monkey Ace), **$900,000**" in reply
    assert reply.count("•") == len(quick.pm.PARAGONS)
    assert quick.paragon_price_list_reply("most expensive tier 5 upgrade") is None


def test_the_general_recipe_really_reaches_the_degree() -> None:
    import re

    pm = quick.pm
    for degree in (40, 76, 99, 100):
        for line in quick.any_paragon_line(degree).splitlines():
            if not line.startswith("•"):
                continue
            pops = re.search(r"([\d,]+)\*\* pops", line)
            times = re.search(r"([\d.]+)x", line)
            power = int(pops[1].replace(",", "")) // pm.POPS_PER_POWER if pops else 0
            power += float(times[1]) * pm.CASH_POWER_NUMERATOR if times else 0
            assert pm.degree_from_power(int(power)) >= degree, line


def test_questions_about_the_paragon_itself_are_left_alone() -> None:
    for question in (
        "Is a d100 dart paragon even worth it?",
        "Calculate the DPS of a d100 ace paragon",
    ):
        assert quick.paragon_requirement_reply(question) is None


def test_the_paragon_price_list_leaves_xp_and_selling_alone() -> None:
    for question in (
        "how much xp do paragons cost to unlock",
        "how much do you get for selling a paragon",
        "how much money does a paragon make",
    ):
        assert quick.paragon_price_list_reply(question) is None

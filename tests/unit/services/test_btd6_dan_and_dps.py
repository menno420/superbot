"""Hero Dan D'Monke and the theoretical maximum DPS (game export 58.1)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_DISBOT = Path(__file__).parents[3] / "disbot"
if str(_DISBOT) not in sys.path:
    sys.path.insert(0, str(_DISBOT))

from services import (  # noqa: E402
    btd6_context_service,
    btd6_data_service,
    btd6_live_query_service,
    btd6_resolver_service,
    btd6_stats_service,
)

_reply = btd6_context_service.deterministic_btd6_list_reply


def _tier(tower_id: str, code: str) -> dict:
    stats = btd6_stats_service.get_tower_stats(tower_id)
    assert stats is not None
    tier = stats.tier(code)
    assert tier is not None
    return tier


@pytest.mark.parametrize(
    "text",
    [
        "who is Dan D'Monke",
        "who is dan d\u2019monke",
        "dan dmonke cost",
        "tell me about the masqued macaque",
    ],
)
def test_dan_is_found_by_his_names(text: str) -> None:
    heroes = btd6_resolver_service.resolve(text).heroes
    assert [hero.id for hero in heroes] == ["dan_dmonke"]


@pytest.mark.parametrize("text", ["who is dan", "en dan de bloons", "dan doe ik het"])
def test_the_dutch_word_dan_is_not_the_hero(text: str) -> None:
    assert btd6_resolver_service.resolve(text).heroes == ()


async def test_who_is_dan_has_his_price_form_and_level_texts() -> None:
    facts = "\n".join((await btd6_context_service.build("who is Dan D'Monke")).facts)
    assert "base cost: 650" in facts
    assert "The Masqued Macaque" in facts
    assert "Level 20: The more perilous the battle" in facts
    assert "slows bloons" not in facts


def test_dan_has_twenty_levels_and_his_other_form() -> None:
    stats = btd6_stats_service.get_hero_stats("dan_dmonke")
    assert stats is not None and stats.base_cost == 650
    assert len(stats.level_codes()) == 20
    level = stats.level("10")
    assert level is not None
    assert [form["name"] for form in level["subtowers"]] == ["The Masqued Macaque"]
    assert "Rabble Rouser" in [ability["name"] for ability in level["abilities"]]


def test_every_hero_has_stats_and_a_live_event_name() -> None:
    heroes = btd6_data_service.get_dataset().heroes
    assert len(heroes) == 18
    for hero in heroes:
        assert btd6_stats_service.get_hero_stats(hero.id) is not None, hero.id
        assert hero.id in btd6_live_query_service._HERO_ID_TO_API_KEY


def test_tack_zone_dps_is_the_sum_from_the_export() -> None:
    attack = _tier("tack_shooter", "005")["attacks"][0]
    assert (attack["count"], attack["rate"]) == (32, 0.224)
    reply = _reply("how much dps does a tack zone do") or ""
    assert "0-0-5 Tack Shooter" in reply
    assert "**143 damage per second**" in reply  # 32 x 1 / 0.224
    assert "MOAB-Class: at most about **286**" in reply  # 32 x 2 / 0.224
    assert "theoretical maximum" in reply


def test_a_tower_without_a_code_means_no_upgrades() -> None:
    reply = _reply("dps of a tack shooter") or ""
    assert "0-0-0 Tack Shooter" in reply and "**7.1 damage per second**" in reply


@pytest.mark.parametrize(
    ("tower_id", "code"),
    [
        ("tack_shooter", "500"),  # burns
        ("dart_monkey", "004"),  # critical hits
        ("engineer_monkey", "100"),  # sentries
        ("monkey_buccaneer", "001"),  # guns that take turns
    ],
)
def test_no_total_where_part_of_the_damage_is_unread(tower_id: str, code: str) -> None:
    assert "allDamageKnown" not in _tier(tower_id, code)


def test_an_unknown_total_keeps_the_honest_answer() -> None:
    reply = _reply("5-0-0 tack shooter dps") or ""
    assert "won't guess a DPS total" in reply
    assert "damage per second" not in reply


def test_every_known_tier_has_complete_shots() -> None:
    known = 0
    for tower in btd6_data_service.get_dataset().towers:
        stats = btd6_stats_service.get_tower_stats(tower.id)
        for tier in (stats.tiers if stats else {}).values():
            if not tier.get("allDamageKnown"):
                continue
            known += 1
            assert not tier.get("subtowers")
            for attack in tier["attacks"]:
                for shot in attack["shots"]:
                    assert shot["count"] >= 1 and shot["rate"] > 0
    assert known > 300

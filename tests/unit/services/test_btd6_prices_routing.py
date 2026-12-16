"""Game-data prices + routing for paragon-cost and single-map questions.

Prices are read off Btd6ModHelper/btd6-game-data @ 58.1: hero TowerModel.cost
and the paragon UpgradeModel cost. Routing pins the owner live-test misses of
2026-12-16 — "what does the sniper paragon cost" and "is cubism a water map"
went to the general path with zero grounding.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

_DISBOT = Path(__file__).parents[3] / "disbot"
if str(_DISBOT) not in sys.path:
    sys.path.insert(0, str(_DISBOT))

from services import ai_task_router, btd6_context_service  # noqa: E402
from utils.btd6 import paragon_math  # noqa: E402

_DATA = _DISBOT / "data" / "btd6"


def _load(rel: str) -> dict:
    return json.loads((_DATA / rel).read_text("utf-8"))


@pytest.mark.parametrize(
    ("hero", "cost"),
    [("ezili", 550), ("etienne", 650), ("corvus", 1325), ("quincy", 540)],
)
def test_hero_base_cost_matches_game_data(hero, cost):
    heroes = {h["id"]: h for h in _load("heroes.json")["heroes"]}
    assert heroes[hero]["base_cost"] == cost


@pytest.mark.parametrize(
    ("paragon_file", "tower_file", "cost"),
    [
        ("ballistic_obliteration_missile_bunker", "bomb_shooter", 650_000),
        ("master_builder", "engineer_monkey", 600_000),
        ("navarch_of_the_seas", "monkey_buccaneer", 550_000),
    ],
)
def test_paragon_cost_matches_game_data(paragon_file, tower_file, cost):
    assert _load(f"stats/paragons/{paragon_file}.json")["cost"] == cost
    assert _load(f"stats/{tower_file}.json")["paragon_cost"] == cost


def test_paragon_math_costs_agree_with_paragon_files():
    by_id = {p.paragon_id: p for p in paragon_math.PARAGONS}
    for path in sorted((_DATA / "stats" / "paragons").glob("*.json")):
        data = json.loads(path.read_text("utf-8"))
        assert by_id[path.stem].base_price_medium == data["cost"], path.stem


@pytest.mark.parametrize(
    "text",
    [
        "what does the ace paragon cost",
        "what does the sniper paragon cost",
        "how much is the sub paragon",
        "is cubism a water map",
        "is ship capture a water map",
        "tell me about the ascent map",
        "does dark castle have removables",
    ],
)
def test_routes_to_btd6(text):
    assert ai_task_router.classify(text).route == "btd6.answer"


@pytest.mark.parametrize(
    "text",
    [
        "she is a paragon of virtue",
        "can you map this json for me",
        "the map of the logs in my server",
    ],
)
def test_stays_general(text):
    assert ai_task_router.classify(text).route == "general.nl_answer"


def test_single_map_question_is_grounded():
    ctx = asyncio.run(btd6_context_service.build("is cubism a water map"))
    line = next(f for f in ctx.facts if f.startswith("[btd6_map] Cubism —"))
    assert "Beginner map" in line and "has water" in line


def test_blank_removables_is_unknown_not_none():
    ctx = asyncio.run(btd6_context_service.build("does dark castle have removables"))
    line = next(f for f in ctx.facts if f.startswith("[btd6_map] Dark Castle —"))
    assert "no removables" not in line
    assert "not recorded" in line

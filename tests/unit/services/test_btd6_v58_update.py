"""Game v58.1 data refresh — pin what the AI is grounded with for the content
the update changed (Btd6ModHelper/btd6-game-data @ 58.1).

Each assertion is a fact read off the dump, not off the wiki: the two new
towers, the new Sniper paragon, a repriced upgrade, the Mermonkey pierce buff
moving into Monkey Knowledge, and the three new maps. If one of these breaks,
either the data regressed or a newer dump changed the fact — re-check the dump.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_DISBOT = Path(__file__).parents[3] / "disbot"
if str(_DISBOT) not in sys.path:
    sys.path.insert(0, str(_DISBOT))

from services import btd6_context_service  # noqa: E402

_DATA = _DISBOT / "data" / "btd6"


def _load(rel: str) -> dict:
    return json.loads((_DATA / rel).read_text("utf-8"))


def test_catalog_is_stamped_v58():
    # towers.json is the version of record: postgres auto-seed fires on a bump.
    assert _load("towers.json")["game_version"] == "58.1"


def test_new_towers_are_catalogued_with_game_prices():
    towers = {t["id"]: t for t in _load("towers.json")["towers"]}
    sky, scrap = towers["skywarden"], towers["bloonscrapper"]
    assert (sky["category"], sky["base_cost"]) == ("magic", 205)
    assert (scrap["category"], scrap["base_cost"]) == ("support", 850)
    assert sky["upgrade_paths"]["top"][0] == "Aerial Attunement"
    assert sky["upgrade_costs"]["mid"][4] == 32000  # Stormwrath Archon
    assert scrap["upgrade_paths"]["bot"][4] == "Roving Instrument Of Termination"
    assert scrap["upgrade_costs"]["top"][4] == 43210  # Omni-Scrapper


def test_catalog_costs_match_stats_files():
    # The runtime reads costs from towers.json; it must agree with the
    # game-sourced stats files for every tower and every upgrade.
    paths = {"top": 1, "mid": 2, "bot": 3}
    for tower in _load("towers.json")["towers"]:
        stats = _load(f"stats/{tower['id']}.json")
        assert stats["base_cost"] == tower["base_cost"], tower["id"]
        by_slot = {(u["path"], u["tier"]): u["cost"] for u in stats["upgrades"]}
        for key, path in paths.items():
            for tier, cost in enumerate(tower["upgrade_costs"][key], start=1):
                assert by_slot[(path, tier)] == cost, (tower["id"], key, tier)


async def test_grounds_new_tower_cost():
    ctx = await btd6_context_service.build("how much does a skywarden cost")
    blob = "\n".join(ctx.facts)
    assert "Skywarden — base cost: 205" in blob
    assert "Farwind Seer ($19000)" in blob


async def test_grounds_repriced_upgrade():
    ctx = await btd6_context_service.build(
        "how much is even faster shooting on tack shooter",
    )
    assert "Even Faster Shooting ($220)" in "\n".join(ctx.facts)


async def test_grounds_new_paragon_by_its_name():
    ctx = await btd6_context_service.build("how much is the spider monkey paragon")
    blob = "\n".join(ctx.facts)
    assert "S.P.I.D.E.R. Monkey" in blob
    assert "800000" in blob or "800,000" in blob


async def test_grounds_coral_sharpening_knowledge():
    ctx = await btd6_context_service.build(
        "what does the coral sharpening monkey knowledge do",
    )
    assert "Lord of the Abyss 40%" in "\n".join(ctx.facts)


def test_mermonkey_pierce_buff_moved_to_knowledge():
    stats = json.dumps(_load("stats/mermonkey.json"))
    assert "PiercePercentageSupport" not in stats
    ids = {k["id"] for k in _load("monkey_knowledge.json")["knowledge"]}
    assert any("coral" in i for i in ids)


def test_new_maps_present():
    maps = {m["canonical"]: m for m in _load("maps.json")["maps"]}
    assert maps["Ship Capture"]["has_water"] is True
    assert maps["Ascent"]["has_water"] is True
    assert maps["Scrapyard Derby"]["has_water"] is False

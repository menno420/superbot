"""The V-16 gear-set numbers authority (Q-0092) — sim-sane, monotonic, pinned.

The owner delegated the 30-item stat/economy tables to the build session
("full numbers authority": simulation-sane, monotonic per tier, documented).
These tests ARE that contract:

* **Monotonic** — within every family, each tier is strictly better than the
  one below (summed stats), and prices/values/durability rise with it.
* **Sim-sane** — duels on the shared fight engine (``services.fights``) pin
  win-rate bands: mirror fights stay fair, better gear is an edge, and full
  diamond against nothing is dominance but no certainty.  Since 2026-12-24
  (Q-0280) armour stops a share of a hit instead of a fixed amount, so a tier
  gap that used to win 99% now wins about 58%.

Design rationale: docs/planning/gear-set-numbers-2026-06-11.md.
"""

from __future__ import annotations

import random
from dataclasses import astuple

from services.fights import minds
from services.fights.duel import Duel, Duelist
from utils import equipment as eq
from utils.mining import items, market
from utils.mining.recipes import load_recipes

_FAMILIES = ("sword", "shield", "helmet", "chestplate", "leggings", "boots")


def _full_set(tier: str) -> dict[str, str]:
    return {slot: f"{tier} {fam}" for slot, fam in zip(eq.SET_SLOTS, _FAMILIES)}


def _power(item: str) -> int:
    return sum(astuple(eq.item_stats(item)))


# ---------------------------------------------------------------------------
# Monotonicity — every ladder strictly improves with tier
# ---------------------------------------------------------------------------


def test_every_family_ladder_is_strictly_stronger_per_tier():
    for family in _FAMILIES:
        ladder = [f"{tier} {family}" for tier in eq.TIER_ORDER]
        powers = [_power(item) for item in ladder]
        assert powers == sorted(set(powers)), (family, powers)


def test_starters_sit_strictly_below_bronze():
    assert _power("sword") < _power("bronze sword")
    assert _power("shield") < _power("bronze shield")


def test_per_tier_set_totals_rise_monotonically():
    damage, defense, health = [], [], []
    for tier in eq.TIER_ORDER:
        stats = eq.compute_stats(_full_set(tier))
        damage.append(stats.damage)
        defense.append(stats.defense)
        health.append(stats.max_health)
    assert damage == sorted(set(damage)), damage
    assert health == sorted(set(health)), health
    assert defense == sorted(defense), defense  # ties allowed, never a drop


def test_prices_values_and_durability_rise_with_tier():
    for family in _FAMILIES:
        ladder = [f"{tier} {family}" for tier in eq.TIER_ORDER]
        prices = [market.buy_price(i) for i in ladder]
        values = [items.item_value(i) for i in ladder]
        durability = [eq.max_durability(i) for i in ladder]
        assert None not in prices and prices == sorted(set(prices)), (family, prices)
        assert values == sorted(set(values)), (family, values)
        assert None not in durability and durability == sorted(durability), family


# ---------------------------------------------------------------------------
# Economy alignment — forge path + no-arbitrage
# ---------------------------------------------------------------------------


def test_every_set_item_is_forged_from_its_tier_ore():
    recipes = load_recipes()
    for tier in eq.TIER_ORDER:
        for family in _FAMILIES:
            name = f"{tier} {family}"
            assert name in recipes, f"{name!r} has no forge recipe"
            assert tier in recipes[name], (name, recipes[name])


def test_buying_always_costs_more_than_the_materials_sell_for():
    recipes = load_recipes()
    for tier in eq.TIER_ORDER:
        for family in _FAMILIES:
            name = f"{tier} {family}"
            material_value = sum(
                items.item_value(mat) * qty for mat, qty in recipes[name].items()
            )
            price = market.buy_price(name)
            assert price is not None and price > material_value, (
                f"{name!r}: shop {price} must exceed material value "
                f"{material_value} or crafting stops being the cheaper path"
            )


def test_every_wearing_item_is_repairable_via_the_shop_knob():
    # workshop.repair_base derives from GEAR_SHOP — an item that wears but
    # has no shop row would silently become unrepairable.
    missing = [n for n in eq.MAX_DURABILITY if market.buy_price(n) is None]
    assert not missing, missing


# ---------------------------------------------------------------------------
# Sim-sanity — the duel bands (seeded, on the real fight engine)
# ---------------------------------------------------------------------------


def _fighter(gear: dict[str, str]):
    return Duelist(1, "One", stats=eq.compute_stats(gear)).fighter(0)


def _strength(gear: dict[str, str]) -> float:
    """How long you last times how hard you hit: exact, so small edges show."""
    me = _fighter(gear)
    return me.hit * me.most / (1 - me.armour)


def _winrate(one: dict[str, str], two: dict[str, str], n: int = 600) -> float:
    dice, won = random.Random(1234), 0.0
    pair = [Duelist(k, "x", stats=eq.compute_stats(g)) for k, g in ((1, one), (2, two))]
    for _ in range(n):
        duel = Duel(*pair, dice=dice)
        while not duel.is_over:
            a, b = duel.fighters
            for me, other in ((a, b), (b, a)):
                move = minds.duelist(
                    me.special, me.rest, other.special, other.rest, dice
                )
                duel.choose(me.key, move)
            duel.play()
        won += 0.5 if duel.winner is None else duel.winner == 1
    return won / n


def test_mirror_fight_is_fair():
    assert 0.43 <= _winrate(_full_set("iron"), _full_set("iron")) <= 0.57


def test_a_single_piece_a_tier_up_is_a_small_edge():
    # Measured WITHOUT set bonuses in play (both sides one piece short of a set).
    for slot, upgrade in (
        (eq.WEAPON, "silver sword"),
        (eq.CHESTPLATE, "silver chestplate"),
        (eq.BOOTS, "silver boots"),
    ):
        base = _full_set("iron")
        del base[eq.HELMET]
        assert 1 < _strength(base | {slot: upgrade}) / _strength(base) < 1.1


def test_one_full_set_tier_gap_is_an_edge_not_a_decision():
    for lower, higher in zip(eq.TIER_ORDER, eq.TIER_ORDER[1:]):
        rate = _winrate(_full_set(higher), _full_set(lower))
        assert 0.52 <= rate <= 0.75, (lower, higher, rate)


def test_breaking_a_complete_set_for_one_higher_piece_is_a_downgrade():
    # The same-tier bonus outweighs a single next-tier piece, so "upgrade by
    # batches" is the design. The Gear panel warns, and best_loadout knows it.
    broken = _full_set("iron") | {eq.CHESTPLATE: "silver chestplate"}
    assert _strength(broken) < _strength(_full_set("iron"))


def test_full_diamond_vs_bare_is_dominance_but_not_certain():
    assert 0.85 <= _winrate(_full_set("diamond"), {}) <= 0.98


def test_without_gear_everybody_is_the_same():
    me = _fighter({})
    assert (me.most, me.hit, me.armour) == (100, 16, 0)

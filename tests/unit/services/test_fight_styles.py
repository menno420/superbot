"""Staffs, bows and robes: what each changes, and what they leave alone."""

from __future__ import annotations

import pytest

from services.fights import engine, words
from services.fights.duel import HEALTH, HIT, Duel, Duelist, Opponent
from services.fights.engine import Act, Fighter, play_round
from services.fights.moves import ATTACK, BOW, DEFEND, STAFF, SWORD, TRICK
from utils import equipment
from utils.equipment import EffectiveStats, compute_stats
from utils.mining import items, market
from utils.mining.loadout import best_loadout
from utils.mining.recipes import load_recipes

# ruff: noqa: S101, S311

STYLES = ("staff", "bow", "robe")


class Dice:
    """Every hit is a normal one."""

    def randint(self, a: int, b: int) -> int:
        return (a + b) // 2

    def random(self) -> float:
        return 0.99


def _round(mine, theirs, weapon=SWORD):
    a = Fighter(1, 0, 100, 100, 20, "guard", weapon=weapon, kind=weapon.kind)
    b = Fighter(2, 1, 100, 100, 20, "guard")
    did, _ = play_round([a, b], {1: Act(mine), 2: Act(theirs)}, Dice())
    return 100 - a.health, 100 - b.health, did


def _duelist(key, *worn, character="warrior"):
    equipped = {equipment.slot_for(item): item for item in worn}
    return Duelist(key, f"P{key}", character, compute_stats(equipped))


@pytest.mark.parametrize("tier", equipment.TIER_ORDER)
@pytest.mark.parametrize("family", STYLES)
def test_every_style_item_can_be_made_bought_worn_and_breaks(tier, family):
    name = f"{tier} {family}"
    assert equipment.is_equippable(name)
    assert getattr(equipment.item_stats(name), family) == 1
    assert items.lookup(name) is not None
    assert market.buy_price(name) and tier in load_recipes()[name]
    assert equipment.max_durability(name)
    # Never shown as a number, but visible in the shop and the pickers.
    assert equipment.STYLE_EMOJI[family] in equipment.describe_stats_compact(name)
    labels = [label for label, _ in equipment.describe_stats(equipment.item_stats(name))]
    assert family.title() not in labels


def test_the_weapon_and_the_robe_change_how_somebody_fights():
    sword = _duelist(1, "iron sword", "iron chestplate")
    staff = _duelist(1, "iron staff", "iron robe")
    bow = _duelist(1, "iron bow")
    assert (sword.weapon, staff.weapon, bow.weapon) == (SWORD, STAFF, BOW)
    assert (sword.wears_robe, staff.wears_robe) == (False, True)
    assert sword.fighter(0).focus == 0 and staff.fighter(0).focus > 0


def test_a_spell_gets_further_through_a_guard_and_is_hit_back_less():
    sword_back, sword_dealt, _ = _round(ATTACK, DEFEND)
    staff_back, staff_dealt, _ = _round(ATTACK, DEFEND, STAFF)
    assert staff_dealt > sword_dealt
    assert staff_back <= sword_back


def test_a_bow_grazes_somebody_who_attacks_first():
    _, sword_dealt, sword = _round(TRICK, ATTACK)
    _, bow_dealt, bow = _round(TRICK, ATTACK, BOW)
    assert sword_dealt == 0 and sword.blows[0].how == engine.TOO_LATE
    assert 0 < bow_dealt < 20 and bow.blows[0].how == engine.GRAZED


def test_a_robe_brings_the_special_move_closer_by_defending():
    plain = Fighter(1, 0, 100, 100, 20, "guard", rest=3)
    robed = Fighter(2, 1, 100, 100, 20, "guard", rest=3, focus=1)
    play_round([plain, robed], {1: Act(DEFEND), 2: Act(DEFEND)}, Dice())
    assert robed.rest == plain.rest - 1


def test_gear_on_both_sides_does_not_make_the_fight_longer():
    """Otherwise a Healer, who mends a share of health, gains from every tier."""
    bare = HEALTH / HIT
    for tier in equipment.TIER_ORDER:
        worn = (f"{tier} sword", f"{tier} shield", f"{tier} chestplate")
        duel = Duel(_duelist(1, *worn), _duelist(2, *worn))
        for fighter in duel.fighters:
            rounds = fighter.most / (fighter.hit * (1 - fighter.armour))
            assert rounds == pytest.approx(bare, rel=0.02)


def test_equal_duels_and_bot_opponents_are_as_before():
    nothing = Duel(_duelist(1), _duelist(2))
    assert [(f.most, f.hit) for f in nothing.fighters] == [
        (HEALTH, HIT),
        (HEALTH, HIT),
    ]
    run = Duel(_duelist(1), Opponent(2, "Bot", "warrior", health=80, hit=9))
    assert [(f.most, f.hit) for f in run.fighters][1] == (80, 9)


def test_equip_best_keeps_how_somebody_fights():
    pack = {"bronze staff": 1, "diamond sword": 1, "diamond chestplate": 1}
    pack["bronze robe"] = 1
    worn = {equipment.WEAPON: "bronze staff", equipment.CHESTPLATE: "bronze robe"}
    picks = best_loadout(pack, worn)
    assert picks[equipment.WEAPON] == "bronze staff"
    assert picks[equipment.CHESTPLATE] == "bronze robe"
    # The starter sword is no choice, and nothing worn means the strongest.
    for now in ({equipment.WEAPON: "sword"}, {}):
        assert best_loadout(pack, now)[equipment.WEAPON] == "diamond sword"
    tie = {"iron bow": 1, "iron staff": 1, "iron sword": 1}
    assert best_loadout(tie)[equipment.WEAPON] == "iron sword"


def test_a_set_with_a_staff_and_a_robe_gets_the_bonus():
    worn = {
        slot: f"iron {family}"
        for slot, family in zip(
            equipment.SET_SLOTS,
            ("staff", "shield", "helmet", "robe", "leggings", "boots"),
            strict=True,
        )
    }
    assert equipment.active_set_tier(worn) == "iron"
    pack = dict.fromkeys(worn.values(), 1)
    assert best_loadout(pack, {equipment.WEAPON: "iron staff"}) == worn


def test_the_lines_say_which_weapon_hit():
    event = {"move": ATTACK, "damage": 12, "how": engine.HIT}
    assert words.tell(event, "A", "B") == "⚔️ A strikes B for **12**."
    assert words.tell(event | {"weapon": "staff"}, "A", "B").startswith("🪄 A blasts")
    assert words.tell(event | {"weapon": "bow"}, "A", "B").startswith("🏹 A shoots")
    grazed = {"move": TRICK, "damage": 5, "how": engine.GRAZED, "weapon": "bow"}
    assert "**5**" in words.tell(grazed, "A", "B")
    robed = {"move": DEFEND, "charged": True}
    assert "gathers power" in words.tell(robed, "A", "B")


def test_a_style_number_is_never_added_to_a_fight():
    stats = EffectiveStats(staff=1, bow=1, robe=1)
    fighter = Duelist(1, "A", "warrior", stats).fighter(0)
    assert (fighter.hit, fighter.most) == (HIT, HEALTH)

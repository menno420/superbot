"""Characters and stats: what they learn, and that nothing is closed to anybody."""

from __future__ import annotations

import os

import pytest

from services import game_xp_service
from services.adventure.heroes import HEROES, SKILL_STATS, SPECIALS
from utils import characters as c
from utils.character_card import CardText, StatRow, render_card, render_lineup
from utils.character_render import ASSET_DIR, build_character_spec

WANDERER = c.CHARACTERS[c.WANDERER]


def test_every_character_is_complete():
    assert set(c.CHARACTERS) == set(HEROES)
    assert len({HEROES[key].special for key in c.CHARACTERS}) == len(c.CHARACTERS)
    assert all(HEROES[key].special in SPECIALS for key in c.CHARACTERS)
    for who in c.CHARACTERS.values():
        assert set(who.ahead) <= set(c.STATS) and set(who.learns) <= set(c.STATS)
        if who is not WANDERER:
            for part in ("body", "hat", "crest"):
                name = f"character_{who.key}_{part}.png"
                assert os.path.isfile(os.path.join(ASSET_DIR, name)), name


def test_every_action_with_xp_trains_something():
    # Adventures say themselves which stat it was.
    known = set(c.TRAINS) | {"adventure_roll", "adventure_move"}
    assert set(game_xp_service._AWARDS) == known
    for action, shares in c.TRAINS.items():
        assert sum(shares.values()) == pytest.approx(1), action
    trained = {stat for shares in c.TRAINS.values() for stat in shares}
    assert trained == set(c.STATS), "a stat nobody can train"
    assert set(SKILL_STATS.values()) <= set(c.STATS)


def test_a_wanderer_learns_from_everything():
    got = c.gains(WANDERER, {c.STRENGTH: 1}, 10)
    assert got[c.STRENGTH] == 1000
    assert {got[s] for s in c.STATS if s != c.STRENGTH} == {60}
    assert c.gains(WANDERER, {}, 10) == {}


def test_a_character_learns_its_own_faster_but_everything():
    warrior = c.CHARACTERS["warrior"]
    assert c.gains(warrior, {c.STRENGTH: 1}, 4) == {c.STRENGTH: 600}
    assert c.gains(warrior, {c.MAGIC: 1}, 3) == {c.MAGIC: 225}
    assert c.gains(warrior, {c.WITS: 1}, 1) == {c.WITS: 100}


def test_the_start_is_a_lead_not_a_present():
    for who in c.CHARACTERS.values():
        levels = {s.stat.key: s.level for s in c.stat_levels(who, {})}
        assert levels == {key: who.ahead.get(key, 0) for key in c.STATS}


def test_lowest_roll_and_bonus():
    assert [c.lowest_roll(n) for n in (0, 2, 3, 26, 27, 99)] == [1, 1, 2, 9, 10, 10]
    assert c.spell_bonus(3) == 1 and c.spell_bonus(99) == 5
    worth = c.level_bonus({c.STRENGTH: 11, c.HEART: 4, c.LUCK: 5})
    assert (worth.damage, worth.mining_power, worth.max_health, worth.luck) == (2, 2, 8, 1)


def test_a_helmet_takes_the_hat_and_a_sword_the_staff():
    def shown(gear):
        paths = build_character_spec(gear, character="mage").front_paths
        return {os.path.basename(p)[len("character_mage_") : -4] for p in paths}

    assert shown({}) == {"hat", "hand"}
    assert shown({"helmet": "gold helmet"}) == {"crest", "hand"}
    assert shown({"weapon": "iron sword"}) == {"hat"}
    assert build_character_spec({}).front_paths == ()
    assert build_character_spec({}, character="gone").base_sprite_path


def test_pictures_render():
    rows = tuple(
        StatRow(s.label, n, n / 5, s.color) for n, s in enumerate(c.STATS.values())
    )
    text = CardText("Mage", "Level 4", rows, ("Damage +1",), "1 skill point to spend")
    for picture in (
        render_card(build_character_spec({}, character="mage"), text),
        render_lineup(),
    ):
        assert picture and picture.startswith(b"\x89PNG")

"""The trees themselves: what is in them, and what it costs."""

from __future__ import annotations

import random

import pytest

from services.fights.moves import OWN, SPECIALS
from utils import skill_trees as t
from utils.characters import STATS

# ruff: noqa: S101

EVERYTHING = {key: skill.most for key, skill in t.SKILLS.items()}


def _points(level=0, ranks=None, **levels):
    return t.Points(levels, level, ranks or {})


def test_there_is_a_tree_for_every_stat_and_every_skill_helps_twice():
    assert list(t.TREES) == list(STATS)
    moves = [s.key for s in t.SKILLS.values() if s.is_move]
    assert sorted([*moves, *OWN]) == sorted(SPECIALS)
    for tree in t.TREES.values():
        assert tree.size == 12 and {s.ring for s in tree.skills} == {0, 1, 2}
        assert sum(s.is_move for s in tree.skills) == 2
        for skill in tree.skills:
            assert skill.is_move == (not skill.gives)
            if skill.is_move:
                assert skill.label == SPECIALS[skill.key].label
                continue
            gives = set(skill.gives)
            assert gives <= set(t.EFFECTS)
            assert gives & {*t.GAME_EFFECTS, t.SHARED_LUCK}
            assert gives & {*t.FIGHT_EFFECTS, t.SHARED_LUCK}


def test_every_effect_is_used_and_has_words():
    used = {effect for skill in t.SKILLS.values() for effect in skill.gives}
    assert used == set(t.EFFECTS)
    for skill in t.SKILLS.values():
        text = t.describe(skill.at(1))
        assert "{}" not in text and bool(text) == (not skill.is_move)


def test_a_ring_opens_with_the_level_of_its_stat():
    poor = _points(level=99, strength=9)
    assert not poor.why_not(t.SKILLS["strong_arms"])
    assert "Strength level 10" in poor.why_not(t.SKILLS["breaker"])
    assert "Strength level 20" in poor.why_not(t.SKILLS["titan"])
    assert "Heart level 1 " in poor.why_not(t.SKILLS["big_heart"])


def test_own_points_go_first_and_game_levels_pay_for_the_rest():
    now = _points(level=2, ranks={"strong_arms": 3}, strength=1, heart=1)
    strength, heart = t.TREES["strength"], t.TREES["heart"]
    assert (now.own(strength), now.own(heart), now.free) == (0, 1, 0)
    assert "no points" in now.why_not(t.SKILLS["thick_skin"])
    assert not now.why_not(t.SKILLS["big_heart"])
    assert now.total == 1 and now.is_paid
    assert not _points(level=1, ranks={"strong_arms": 3}, strength=1).is_paid
    # What a head start opened closes with it.
    assert not _points(level=9, ranks={"breaker": 1}, strength=9).is_paid


def test_points_without_a_place_are_not_promised():
    first_ring = {"strong_arms": 3, "thick_skin": 3, "heavy_blow": 1}
    assert _points(ranks=first_ring, strength=9).total == 0
    assert _points(level=5).total == 0  # no tree is open yet
    done = _points(level=99, ranks=EVERYTHING, **dict.fromkeys(STATS, 40))
    assert done.total == 0
    assert "all of this" in done.why_not(t.SKILLS["titan"])


def test_skills_that_are_gone_are_ignored():
    assert t.perks({"old_one": 3, "strong_arms": 9}) == {"mining_power": 3, "hit": 3}
    assert t.skill_stats({"lucky_find": 2}).luck == 2


def test_a_part_of_one_is_a_chance_of_one(monkeypatch):
    dice = random.Random(3)
    monkeypatch.setattr(t.random, "random", dice.random)
    total = sum(t.more(2, {t.WOOD: 15}, t.WOOD) for _ in range(4000))
    assert 2.2 < total / 4000 < 2.4
    assert t.more(2, {}, t.WOOD) == 2 and not t.happens({}, t.WEAR)
    assert t.happens({t.WEAR: 100}, t.WEAR)


@pytest.mark.parametrize(
    ("typed", "found"),
    [("Strong arms", "strong_arms"), ("COIN", "coin_toss"), ("strong_arms", "strong_arms"),
     ("s", None), ("", None), ("dragon", None)],
)
def test_finding_a_skill_by_name(typed, found):
    skill = t.find(typed)
    assert (skill.key if skill else None) == found

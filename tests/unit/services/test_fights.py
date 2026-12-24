"""The fight rules that every game shares: pure, so tested without mocks."""

from __future__ import annotations

import itertools
import random

import pytest

from services.adventure.heroes import HEROES
from services.fights import engine, minds, words
from services.fights.duel import LONGEST, Duel, DuelError, Duelist
from services.fights.engine import Act, Fighter, play_round
from services.fights.moves import (
    ATTACK,
    BIG_HIT,
    DEFEND,
    LABELS,
    MOVES,
    SPECIAL,
    SPECIALS,
    TRICK,
    WIND_UP,
)
from utils.characters import CHARACTERS
from utils.equipment import EffectiveStats, compute_stats

# ruff: noqa: S101, S311


class Dice(random.Random):
    """Every hit is a normal one."""

    def randint(self, a: int, b: int) -> int:
        return (a + b) // 2

    def random(self) -> float:
        return 0.99


def _round(mine, theirs, *, one="guard", two="guard", first=None, **more):
    a = Fighter(1, 0, 100, 100, 20, one, **more)
    b = Fighter(2, 1, 100, 100, 20, two)
    dids = play_round([a, b], {1: Act(mine), 2: Act(theirs)}, Dice(), first=first)
    return 100 - a.health, 100 - b.health, dids


def test_attack_defend_and_trick_beat_each_other_in_turn():
    lost, dealt, _ = _round(ATTACK, TRICK)
    assert (lost, dealt) == (0, 20)
    lost, dealt, _ = _round(DEFEND, ATTACK)
    assert (lost, dealt) == (5, 18)
    lost, dealt, _ = _round(TRICK, DEFEND)
    assert (lost, dealt) == (0, 25)
    for same in (ATTACK, DEFEND, TRICK):
        lost, dealt, _ = _round(same, same)
        assert lost == dealt


def test_defend_stops_every_big_hit():
    assert _round(DEFEND, BIG_HIT)[0] == 0
    assert _round(ATTACK, BIG_HIT)[0] == 44
    assert _round(DEFEND, SPECIAL, two="fireball")[0] == 0
    assert _round(TRICK, SPECIAL, two="fireball")[0] == 48


def test_a_shield_wall_stops_everything_and_hits():
    for theirs in (ATTACK, TRICK, BIG_HIT):
        assert _round(SPECIAL, theirs)[:2] == (0, 12)


def test_who_is_tripped_loses_the_turn():
    lost, dealt, (_, tripped) = _round(SPECIAL, SPECIAL, one="trip", two="fireball")
    assert (lost, dealt, tripped.lost) == (0, 14, True)
    # Against a wall it does nothing, and two who trip both fall.
    assert _round(SPECIAL, SPECIAL, one="trip")[:2] == (12, 0)
    assert _round(SPECIAL, SPECIAL, one="trip", two="trip")[:2] == (14, 14)


def test_mend_heals_the_whole_side_but_never_too_much():
    a = Fighter(1, 0, 50, 100, 20, "mend", spell=4)
    b = Fighter(2, 0, 90, 100, 20)
    down = Fighter(3, 0, 0, 100, 20)
    foe = Fighter(4, 1, 100, 100, 20)
    play_round([a, b, down, foe], {1: Act(SPECIAL), 4: Act(WIND_UP)}, Dice())
    assert (a.health, b.health, down.health) == (84, 100, 0)


def test_a_special_move_rests_for_three_rounds():
    a = Fighter(1, 0, 100, 100, 20, "guard")
    b = Fighter(2, 1, 100, 100, 1)
    rests = []
    for move in (SPECIAL, DEFEND, DEFEND, DEFEND):
        play_round([a, b], {1: Act(move), 2: Act(ATTACK)}, Dice())
        rests.append(a.rest)
    assert rests == [3, 2, 1, 0]


def test_both_can_fall_unless_one_side_acts_first():
    for first, left in ((None, [0, 0]), (0, [5, 0])):
        pair = [Fighter(1, 0, 5, 9, 20), Fighter(2, 1, 5, 9, 20)]
        play_round(pair, {1: Act(ATTACK), 2: Act(ATTACK)}, Dice(), first=first)
        assert [f.health for f in pair] == left


def test_armour_and_weak_spots_are_a_share():
    def hit(**other):
        foe = Fighter(2, 1, 100, 100, 20, **other)
        me = Fighter(1, 0, 100, 100, 20, kind="magic")
        play_round([me, foe], {1: Act(ATTACK), 2: Act(WIND_UP)}, Dice())
        return 100 - foe.health

    assert hit() == 20
    assert hit(armour=0.5) == 10
    assert hit(weak="magic") > 20 > hit(strong="magic") > 10
    assert hit(armour=0.999) == 1


def test_a_group_chooses_whom_to_hit():
    party = [Fighter(n, 0, 30, 30, 5) for n in (1, 2, 3)]
    foe = Fighter(9, 1, 100, 100, 10)
    acts = {n: Act(TRICK) for n in (1, 2, 3)} | {9: Act(ATTACK, (2, 3))}
    dids = play_round([*party, foe], acts, Dice())
    assert [f.health for f in party] == [30, 20, 20]
    # Only who was attacked is too late with a trick.
    assert [d.blows[0].how for d in dids[:3]] == ["hit", "too_late", "too_late"]


def test_improvise_copies_the_last_example():
    def used(theirs, seen=""):
        a = Fighter(1, 0, 100, 100, 20, "improvise")
        b = Fighter(2, 1, 100, 100, 20, "mend")
        return play_round([a, b], {1: Act(SPECIAL), 2: Act(theirs)}, Dice(), seen=seen)

    assert used(SPECIAL)[0].special == "mend"
    assert used(ATTACK, seen="trip")[0].special == "trip"
    assert used(ATTACK)[0].special in set(SPECIALS) - {"improvise"}


def test_everything_that_can_happen_has_words():
    moves = [*MOVES, WIND_UP, BIG_HIT]
    for mine, theirs in itertools.product(moves, repeat=2):
        for one, two in itertools.product(SPECIALS, repeat=2):
            for did in _round(mine, theirs, one=one, two=two)[2]:
                line = words.tell(words.event_of(did), "Ann", "Bo")
                assert line and "None" not in line


# ---------------------------------------------------------------------- a duel


def _wins(one: Duelist, two: Duelist, play_one, play_two, games: int = 500) -> float:
    won = 0.0
    for seed in range(games):
        dice = random.Random(seed)
        duel = Duel(one, two, dice=dice)
        while not duel.is_over:
            a, b = duel.fighters
            duel.choose(a.key, play_one(a, b, dice))
            duel.choose(b.key, play_two(b, a, dice))
            duel.play()
        won += 0.5 if duel.winner is None else duel.winner == one.key
    return won / games


def _good(me, other, dice):
    return minds.duelist(me.special, me.rest, other.special, other.rest, dice)


def test_doing_the_same_thing_every_time_is_beaten():
    """The old duel was won by only attacking."""
    # Who knows what is coming wins nearly always.
    for always, answer in ((ATTACK, DEFEND), (DEFEND, TRICK), (TRICK, ATTACK)):
        won = _wins(
            Duelist(1, "a"),
            Duelist(2, "b"),
            lambda *_a, m=always: m,
            lambda *_a, m=answer: m,
            100,
        )
        assert won < 0.05


def test_starting_does_not_matter_and_characters_are_close():
    for one, two in itertools.combinations(CHARACTERS, 2):
        won = _wins(Duelist(1, "a", one), Duelist(2, "b", two), _good, _good, 300)
        assert 0.3 < won < 0.7, (one, two, won)


def test_better_gear_helps_but_is_no_wall():
    def full(tier):
        pieces = ("sword", "shield", "helmet", "chestplate", "leggings", "boots")
        slots = ("weapon", "shield", "helmet", "chestplate", "leggings", "boots")
        return compute_stats(
            {s: f"{tier} {p}" for s, p in zip(slots, pieces, strict=True)}
        )

    none, iron, diamond = EffectiveStats(), full("iron"), full("diamond")

    def against(mine, theirs):
        return _wins(
            Duelist(1, "a", stats=mine), Duelist(2, "b", stats=theirs), _good, _good
        )

    assert 0.02 < against(none, diamond) < 0.2
    assert 0.3 < against(iron, full("silver")) < 0.5


def test_magic_makes_special_moves_stronger_in_a_duel():
    def fireball(spell):
        duel = Duel(Duelist(1, "a", "mage", spell=spell), Duelist(2, "b"), dice=Dice())
        duel.choose(1, SPECIAL)
        duel.choose(2, ATTACK)
        duel.play()
        return duel.fighters[1].most - duel.fighters[1].health

    assert fireball(5) - fireball(0) == 10


def test_a_resting_move_is_refused_and_a_duel_always_ends():
    duel = Duel(Duelist(1, "a", "warrior"), Duelist(2, "b", "warrior"))
    for key in (1, 2):
        duel.choose(key, SPECIAL)
    assert duel.is_ready
    duel.play()
    with pytest.raises(DuelError, match="in 3 rounds"):
        duel.choose(1, SPECIAL)
    while not duel.is_over:
        for key in (1, 2):
            duel.choose(key, DEFEND)
        duel.play()
    assert duel.round == LONGEST + 1 and duel.winner is None
    with pytest.raises(DuelError):
        duel.choose(1, ATTACK)


def test_when_both_fall_who_was_ahead_wins():
    duel = Duel(Duelist(1, "a"), Duelist(2, "b"), dice=Dice())
    duel.fighters[0].health, duel.fighters[1].health = 3, 5
    for key in (1, 2):
        duel.choose(key, ATTACK)
    duel.play()
    assert duel.both_fell and duel.winner == 2


def test_a_character_has_the_same_move_everywhere():
    assert set(CHARACTERS) == set(HEROES)
    for key in CHARACTERS:
        assert Duelist(1, "a", key).special == HEROES[key].special
    assert set(LABELS) == set(MOVES)
    assert Duelist(1, "a", "gone").special == "improvise"


# ------------------------------------------------------- an enemy's own choices


def test_an_enemy_shows_its_big_hit_and_its_guard():
    dice, seen = random.Random(4), set()
    mood = minds.Plan()
    for _ in range(400):
        shown = (mood.winding_up, mood.guarding)
        move = minds.monster(mood, dice)
        assert (move == BIG_HIT) == shown[0]
        assert (move == DEFEND) == shown[1]
        minds.after(mood, move, False, dice)
        seen.add(move)
    assert seen == {ATTACK, TRICK, DEFEND, WIND_UP, BIG_HIT}
    mood.winding_up = True
    minds.after(mood, BIG_HIT, True, dice)
    assert not mood.winding_up


def test_constants_are_what_the_screens_say():
    assert engine.SPECIAL_REST == 3

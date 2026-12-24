"""The endless run of duels: its rules, without Discord."""

from __future__ import annotations

import random
import statistics

import pytest

from services.duel_run import DuelRun
from services.fights.duel import Duelist
from services.fights.moves import ATTACK, DEFEND, SPECIAL, TRICK
from services.game_run_service import record_line
from services.quiz.levels import EASY, HARD, LEVELS, NORMAL

# ruff: noqa: S101, S311


def _duel(run: DuelRun):
    return run.duel(Duelist(1, "Ann", "mage"), 2)


def _play(level, *, looks: bool, seed: int) -> int:
    run, dice = DuelRun(level), random.Random(seed)
    while not run.is_over:
        duel = _duel(run)
        duel.dice = dice
        while not duel.is_over:
            move = ATTACK
            if looks and run.mood.winding_up:
                move = DEFEND
            elif looks and run.mood.guarding:
                move = TRICK
            elif looks and not duel.fighters[0].rest:
                move = SPECIAL
            run.turn(duel, move)
        run.settle(won=duel.winner == 1)
    return run.beaten


@pytest.mark.parametrize("level", LEVELS.values(), ids=lambda x: x.label)
def test_watching_what_it_shows_gets_you_further(level):
    looks = [_play(level, looks=True, seed=n) for n in range(150)]
    only_attacks = [_play(level, looks=False, seed=n) for n in range(150)]
    assert statistics.mean(looks) > statistics.mean(only_attacks) * 1.5
    assert max(looks) < 40  # and every run ends


def test_records_stay_comparable_with_before_the_shared_fights():
    for level, usual in ((EASY, 13), (NORMAL, 10), (HARD, 7)):
        median = statistics.median(_play(level, looks=True, seed=n) for n in range(150))
        assert abs(median - usual) <= 2


def test_every_opponent_is_stronger_than_the_last():
    run = DuelRun(NORMAL)
    before = _duel(run).fighters[1]
    run.settle(won=True)
    after = _duel(run).fighters[1]
    assert after.most > before.most and after.hit > before.hit
    run.settle(won=False)
    assert _duel(run).fighters[1] == after  # the same one again
    assert (run.beaten, run.lives) == (1, NORMAL.lives - 1)


def test_defend_stops_the_big_hit_and_a_new_duel_starts_calm():
    run = DuelRun(HARD)
    duel = _duel(run)
    run.mood.winding_up = True
    run.turn(duel, DEFEND)
    assert "nobody" in duel.lines[1] and duel.fighters[0].health == 100
    run.mood.winding_up = True
    _duel(run)
    assert not run.mood.winding_up


def test_a_beaten_opponent_does_not_hit_back():
    run = DuelRun(EASY)
    duel = _duel(run)
    duel.fighters[1].health = 1
    run.mood.winding_up = True
    run.turn(duel, ATTACK)
    assert len(duel.lines) == 1 and duel.winner == 1
    assert duel.fighters[0].health == 100


def test_what_is_said_about_a_record():
    assert record_line(HARD, 4, 0, "beaten") == "🥇 **New record on Hard!**"
    assert record_line(HARD, 4, 3, "beaten").endswith("It was 3.")
    assert record_line(HARD, 3, 3, "beaten") == "Your record on Hard: 3 beaten"

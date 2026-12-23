"""The endless run of duels: its rules, without Discord."""

from __future__ import annotations

import random
import statistics
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from cogs.deathmatch_cog import _Duel
from services import duel_run
from services.duel_run import ATTACK, DEFEND, DuelRun
from services.game_run_service import record_line
from services.quiz.levels import EASY, HARD, LEVELS, NORMAL

# ruff: noqa: S101

ME, BOT = SimpleNamespace(id=1), SimpleNamespace(id=2)


def _duel(run: DuelRun) -> _Duel:
    return _Duel(ME, BOT, p2_stats=run.opponent())


def _rolls(*values: float):
    return patch.object(duel_run.random, "random", side_effect=list(values))


def _play(level, *, looks: bool) -> int:
    run = DuelRun(level)
    while not run.is_over:
        duel = _duel(run)
        while duel.player1_hp > 0 and duel.player2_hp > 0:
            defend = looks and run.winding_up and duel.player2_hp > 15
            run.turn(duel, DEFEND if defend else ATTACK)
        run.settle(won=duel.player2_hp <= 0)
    return run.beaten


@pytest.mark.parametrize("level", LEVELS.values(), ids=lambda x: x.label)
def test_watching_for_the_big_hit_gets_you_further(level):
    random.seed(7)
    looks = [_play(level, looks=True) for _ in range(400)]
    only_attacks = [_play(level, looks=False) for _ in range(400)]
    assert statistics.mean(looks) > statistics.mean(only_attacks) * 1.2
    assert statistics.median(only_attacks) >= 1  # nobody goes home with nothing
    assert max(looks) < 40  # and every run ends


def test_a_harder_level_ends_sooner():
    random.seed(7)
    easy, normal, hard = (
        statistics.mean(_play(level, looks=True) for _ in range(400))
        for level in (EASY, NORMAL, HARD)
    )
    assert easy > normal > hard


def test_every_opponent_is_stronger_than_the_last():
    run = DuelRun(NORMAL)
    before = run.opponent()
    run.settle(won=True)
    after = run.opponent()
    assert after.max_health > before.max_health and after.damage > before.damage
    run.settle(won=False)
    assert run.opponent() == after  # the same one again
    assert (run.beaten, run.lives) == (1, NORMAL.lives - 1)


def test_defend_blocks_the_big_hit():
    run = DuelRun(HARD)
    duel = _duel(run)
    with _rolls(0.9, 0.0):  # my hit is not critical; the bot winds up
        lines = run.turn(duel, ATTACK)
    assert run.winding_up and "big hit" in lines[1]
    lines = run.turn(duel, DEFEND)
    assert "block" in lines[1] and duel.player1_hp == 100
    assert not run.winding_up and not duel.defense[1]


def test_the_big_hit_is_twice_a_normal_one():
    run = DuelRun(HARD)
    duel = _duel(run)
    run.winding_up = True
    with _rolls(0.9, 0.9):
        run.turn(duel, ATTACK)
    assert duel.player1_hp == 100 - 2 * (15 + run.opponent().damage)


def test_the_big_hit_never_stays_away_for_long():
    run = DuelRun(EASY)
    with patch.object(duel_run.random, "random", return_value=0.9):
        duel = _duel(run)
        said = [run.turn(duel, DEFEND)[1] for _ in range(4)]
    assert [run.winding_up, "big hit" in said[3], "big hit" in said[2]] == [
        True,
        True,
        False,
    ]


def test_a_beaten_opponent_does_not_hit_back():
    run = DuelRun(EASY)
    duel = _duel(run)
    duel.player2_hp = 1
    run.winding_up = True
    assert len(run.turn(duel, ATTACK)) == 1
    assert duel.player1_hp == 100
    run.settle(won=True)
    assert not run.winding_up  # it does not reach the next one


def test_what_is_said_about_a_record():
    assert record_line(HARD, 4, 0, "beaten") == "🥇 **New record on Hard!**"
    assert record_line(HARD, 4, 3, "beaten").endswith("It was 3.")
    assert record_line(HARD, 3, 3, "beaten") == "Your record on Hard: 3 beaten"

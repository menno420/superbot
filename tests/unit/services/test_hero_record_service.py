"""The hero record: deeds from stored rows, and the next skill point."""

from __future__ import annotations

from unittest.mock import AsyncMock

from services import hero_record_service as hero
from utils.characters import CHARACTERS, STATS, WANDERER, stat_levels
from utils.skill_trees import TREES, Points


async def test_deeds_add_up_the_rows(monkeypatch):
    rows = [
        {"story": "a", "ending": "x", "times": 2, "together": 1, "hard": 0},
        {"story": "a", "ending": "y", "times": 1, "together": 1, "hard": 1},
        {"story": "b", "ending": "x", "times": 1, "together": 0, "hard": 0},
        {"story": "b", "ending": None, "times": 1, "together": 0, "hard": 0},
    ]
    adventures = AsyncMock(return_value=rows)
    counts = AsyncMock(return_value={"duel_wins": 3, "fish_kinds": 2})
    monkeypatch.setattr(hero.db, "adventures", adventures)
    monkeypatch.setattr(hero.db, "counts", counts)

    done = await hero.deeds(7, 42)

    assert (done.adventures, done.together, done.hard) == (5, 2, 1)
    assert done.endings == 3  # the same ending key in two stories is two endings
    assert (done.duel_wins, done.fish_kinds, done.best_run) == (3, 2, 0)
    assert adventures.await_args.args == (7, 42)
    assert adventures.await_args.kwargs == {"hard_from": 3}
    assert counts.await_args.args == (7, 42)
    # Only species of today's catalogues count.
    assert counts.await_args.kwargs["fish"] and counts.await_args.kwargs["creatures"]


def _ask(*, character=WANDERER, points=None, ranks=None, level=0, into=0, needed=100):
    who = CHARACTERS[character]
    rows = tuple(stat_levels(who, points or {}))
    have = Points({r.stat.key: r.level for r in rows}, level, ranks or {})
    return hero.next_point(have, rows, who, game_into=into, game_needed=needed)


def test_somebody_new_is_sent_to_a_stat_first():
    # Everything is 100 XP away, but no ring is open yet: a point from a game level
    # would wait, a stat level opens its tree.
    found = _ask()
    assert found.stat is not None and (found.level, found.xp) == (1, 100)
    assert not found.waits


def test_a_tie_goes_to_the_game_level():
    # With a tree open a game level can be spent at once, and any game counts.
    found = _ask(points={"strength": 10_000}, needed=1)
    assert found.stat is None and (found.level, found.xp) == (1, 1)


def test_a_nearly_full_stat_beats_the_game_level():
    found = _ask(points={"wits": 9000}, into=0, needed=100)
    assert found.stat.key == "wits" and (found.level, found.xp) == (1, 10)


def test_a_character_is_ahead_and_learns_at_its_own_speed():
    # The Warrior's Strength starts at level 3, so level 4 is far (197 game XP) and
    # Magic is learned slowly (133): Wits, at 100, is next.
    found = _ask(character="warrior", needed=10_000)
    assert (found.stat.key, found.level, found.xp) == ("wits", 1, 100)
    # With Agility and Wits half learned, the Scout reaches Agility first: 50 XP
    # of it, learned from fishing at three quarters, is 67 game XP.
    found = _ask(
        character="wanderer",
        points={"agility": 5000, "heart": 3000},
        needed=10_000,
    )
    assert (found.stat.key, found.xp) == ("agility", 50)


def test_a_full_first_ring_says_the_point_waits():
    first = {s.key: s.most for t in TREES.values() for s in t.skills if s.ring == 0}
    found = _ask(ranks=first, level=60)
    assert found is not None and found.waits


def test_everything_learned_leaves_no_point_to_get():
    every = {s.key: s.most for t in TREES.values() for s in t.skills}
    assert _ask(ranks=every, level=200) is None


def test_enough_points_for_everything_leaves_no_point_to_get():
    everything = sum(t.size for t in TREES.values())
    assert _ask(level=everything) is None


def test_the_sum_of_stats_is_covered():
    """Every stat has an activity that trains it, so none is silently left out."""
    trained = {s for a, shares in hero.TRAINS.items() if a not in hero._ONCE for s in shares}
    assert trained == set(STATS)

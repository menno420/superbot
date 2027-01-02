"""Offline fixtures must play under the real Adventure resolver."""

import random
from dataclasses import replace

import pytest

from services.adventure import rules, story
from services.adventure.bestiary import CREATURES, catalogue, modifier
from services.adventure.heroes import SKILLS
from services.adventure.levels import LEVELS
from services.adventure.state import Adventure
from services.fights import moves


@pytest.mark.parametrize("key", CREATURES)
@pytest.mark.parametrize("level", LEVELS.values())
def test_stock_round_and_reload_for_every_fixture(key, level):
    row = CREATURES[key]
    assert set(row.skills) == set(SKILLS)
    assert row.actions == (
        moves.ATTACK,
        moves.DEFEND,
        moves.TRICK,
        moves.WIND_UP,
        moves.BIG_HIT,
    )
    fight = story.Fight(
        key, story.Outcome("Clear.", "win"), story.Outcome("Back.", "lost")
    )
    scenes = {"start": story.Scene("start", "Meet", row.enemy.name, fight=fight)}
    for result in ("win", "lost"):
        scenes[result] = story.Scene(
            result, result, result, ending=story.Ending(result, result, "⭐")
        )
    scene = story.Story(
        "probe",
        "Probe",
        "⭐",
        "Meet",
        "1",
        "start",
        enemies={key: row.enemy},
        scenes=scenes,
    )
    story.check(scene)
    state = rules.begin(scene, level.key, [(1, "warrior")])
    assert state.foe.most == round(row.enemy.health * level.health)
    dice = random.Random(12)
    for _ in range(16):
        rules.choose(scene, state, 1, moves.ATTACK)
        rules.resolve(scene, state, dice)
        state = Adventure.from_json(state.to_json())
        assert rules.fits(scene, state)
        if state.ending:
            break
    assert state.ending in {"win", "lost"}


def test_read_only_and_limited_senses():
    engine = CREATURES["engine"]
    assert engine.enemy == story.stories()["nightexpress"].enemies["engine"]
    assert engine.can_observe("hearing")
    assert not engine.can_observe("scent")
    assert not CREATURES["vampire"].can_observe("sight")
    with pytest.raises(TypeError):
        engine.skills["heart"] = 100
    with pytest.raises(ValueError):
        catalogue(engine, engine)


@pytest.mark.parametrize(
    "change",
    [
        {"senses": ("telepathy",)},
        {"senses": ("sight", "sight")},
        {"senses": ()},
        {"immune": ("invent",)},
        {"archetype": "omniscient"},
        {"steam": True},
        {"steam": -1},
        {"history": "  "},
    ],
)
def test_bad_traits(change):
    with pytest.raises(ValueError):
        replace(CREATURES["engine"], **change)


@pytest.mark.parametrize(
    "change",
    [
        {"weak": "invent"},
        {"key": "other:scope"},
        {"strong": "cunning"},
        {"health": False},
        {"damage": 101},
        {"heals": float("nan")},
        {"scales": 1},
        {"heals": 0.1, "weak": ""},
        {"half": story.Half("shift", "wind up", "bogus")},
    ],
)
def test_bad_enemy(change):
    row = CREATURES["engine"]
    with pytest.raises(ValueError):
        replace(row, enemy=replace(row.enemy, **change))


def test_d20_projection():
    assert [modifier(n) for n in (0, 24, 25, 50, 75, 100, 113)] == [0, 0, 1, 2, 3, 4, 4]
    for n in (-1, False, 1.0, "0"):
        with pytest.raises(ValueError):
            modifier(n)


def test_reference_matches_runtime():
    from tools.game_sim.adventure_catalogue import DOCUMENT, MARKER, tables

    assert DOCUMENT.read_text(encoding="utf-8").split(MARKER)[1] == "\n\n" + tables()
    doc = DOCUMENT.read_text(encoding="utf-8")
    assert all(f"| {status} |" in doc for status in moves.STATUSES)
    assert all(kind in doc for kind in moves.KINDS)

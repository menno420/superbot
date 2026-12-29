"""The storyteller as a Dungeon Master: what it remembers of the party's deeds."""

import json
import random
from types import SimpleNamespace

import pytest

from services.adventure import recall, rules, story, storyteller
from services.adventure.story import stories
from tests.unit.services.test_adventure_storyteller import ANN, BOB, played
from views.adventure.render import event_text


def _whole_games(seeds=8):
    for key in stories():
        for seed in range(seeds):
            yield key, seed


def test_before_is_the_journal_of_earlier_turns_only():
    later = 0
    for key, seed in _whole_games():
        for game, turns, lines in played(key, seed=seed):
            heard = storyteller.what_it_hears(game, turns, lines)
            wanted = storyteller._deeds(game.story, turns[:-1])
            assert heard.get("before", []) == wanted
            # Whatever happens in the turn being told changes nothing in it.
            now = {**turns[-1], "events": [{"kind": "found", "item": "never"}]}
            again = storyteller.what_it_hears(game, [*turns[:-1], now], "")
            assert again.get("before", []) == wanted
            visited = {
                f"{game.story.scenes[turn['scene']].title}:" for turn in turns[:-1]
            }
            assert all(any(line.startswith(t) for t in visited) for line in wanted)
            later += bool(wanted)
    assert later


@pytest.mark.parametrize("key", list(stories()))
def test_the_first_turn_has_no_before(key):
    game, turns, lines = next(played(key))
    assert "before" not in storyteller.what_it_hears(game, turns, lines)


def test_a_choice_of_the_first_turn_is_still_there_in_the_third():
    *_, (game, turns, lines) = played(most=3)
    label = next(e["label"] for e in turns[0]["events"] if e["kind"] == "chosen")
    heard = storyteller.what_it_hears(game, turns, lines)
    assert len(turns) == 3
    assert label in heard["before"][0]


def test_before_is_bounded_and_has_no_members():
    for key, seed in _whole_games():
        for game, turns, lines in played(key, seed=seed):
            heard = storyteller.what_it_hears(game, turns, lines)
            before = heard.get("before", [])
            assert len(before) <= recall.MOST
            assert sum(map(len, before)) <= storyteller._BEFORE
            text = json.dumps(heard, ensure_ascii=False)
            assert len(text) < 6_000
            assert str(ANN) not in text
            assert str(BOB) not in text
            assert "<@" not in text


def test_a_long_journal_keeps_its_latest_deeds(monkeypatch):
    lines = [f"Place {n}: " + "x" * 300 for n in range(8)]
    monkeypatch.setattr(recall, "so_far", lambda _story, _turns: list(lines))
    kept = storyteller._deeds(None, [])
    assert 0 < len(kept) < len(lines)
    assert kept == lines[-len(kept) :]


def _way(key, goto):
    return {
        "key": key,
        "label": key.title(),
        "emoji": "➡️",
        "win": {"text": "ok", "goto": goto},
    }


def test_a_detour_of_the_dungeon_master_is_remembered():
    tale = story.parse(
        "tale",
        {
            "title": "T",
            "emoji": "🚂",
            "teaser": "t",
            "minutes": "1",
            "start": "car",
            "items": {"ticket": {"label": "Ticket", "emoji": "🎫"}},
            "enemies": {},
            "scenes": {
                "car": {
                    "title": "Car",
                    "text": "c",
                    "options": [_way("go", "corridor")],
                    "between": [
                        {
                            "kind": "find",
                            "title": "A dropped bag",
                            "about": "any time",
                            "text": "A bag.",
                            "gain": ["ticket"],
                        },
                    ],
                },
                "corridor": {
                    "title": "Corridor",
                    "text": "c",
                    "options": [_way("walk", "cab")],
                },
                "cab": {
                    "title": "Cab",
                    "text": "c",
                    "options": [_way("open", "end")],
                },
                "end": {
                    "title": "End",
                    "text": "e",
                    "ending": {"key": "done", "title": "Done", "emoji": "🏁"},
                },
            },
        },
    )
    dice = random.Random(1)
    state = rules.begin(tale, 2, [(ANN, "warrior")])
    assert rules.plan(tale, state, "A dropped bag")
    turns = []
    for _ in range(2):
        where, turn = state.scene, state.turn
        for hero in state.to_move:
            rules.choose(tale, state, hero.user_id, rules.options(tale, state)[0].key)
        rules.resolve(tale, state, dice)
        turns.append(
            {"turn": turn, "scene": where, "events": state.events, "told": None},
        )
    game = SimpleNamespace(
        story=tale,
        state=state,
        scene=tale.scenes[state.scene],
        told="",
    )
    heard = storyteller.what_it_hears(game, turns, event_text(state.events, tale))
    assert heard["before"] == [
        "Car: chose “Go”, came upon “A dropped bag”, got Ticket."
    ]

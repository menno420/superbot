"""Replay resolved turns without exposing the current ballot or hidden routes."""

import json
import random

import pytest

from services.adventure import library, rules
from services.adventure.state import Adventure
from services.adventure.story import (
    Check,
    Ending,
    Enemy,
    Fight,
    Option,
    Outcome,
    Scene,
    Story,
)
from services.adventure_service import ACTIVE, FINISHED, PAUSED, Game
from views.adventure.history import pages


@pytest.fixture
def game(monkeypatch):
    win = Outcome("The door opens.", "hall")
    finish = Outcome("You find land.", "port")
    story = Story(
        "test",
        "Test",
        "⚓",
        "At sea",
        "5",
        "door",
        enemies={"rat": Enemy("rat", "Rat", "🐀", 100, 2, "Ready")},
        scenes={
            "door": Scene(
                "door",
                "Door",
                "A locked door.",
                options=(
                    Option("push", "Push", "💪", win, Check("might", 12), win),
                    Option("pull", "Pull", "💪", win, Check("might", 12), win),
                    Option("secret", "Secret key", "🔑", win, needs="key"),
                ),
            ),
            "hall": Scene("hall", "Hall", "A rat!", fight=Fight("rat", finish, finish)),
            "port": Scene(
                "port", "Port", "Home again.", ending=Ending("home", "Safe", "⚓")
            ),
        },
    )
    monkeypatch.setattr(library, "known", lambda key: story)
    state = rules.begin(story, 2, [(1, "warrior"), (2, "mage")])
    return Game(1, 2, 3, 1, story.key, 2, "fast", ACTIVE, 1, 1, state=state)


def _play(game, choices):
    state = game.state
    for who, move in choices.items():
        rules.choose(game.story, state, who, move)
    row = {"scene": state.scene, "turn": state.turn, "choices": choices}
    rules.resolve(game.story, state, random.Random(7))
    return json.loads(json.dumps(dict(row, events=state.events)))


def test_replay_after_pause_preserves_rolls_and_rounds_without_spoilers(game):
    assert "first turn" in pages(game, [])[0]
    turns = [_play(game, {1: "push", 2: "pull"})]
    turns += [_play(game, {1: rules.DEFEND}) for _ in range(2)]
    turns[0]["told"] = "The hinges shriek."
    turns[1]["choices"]["1"] = "Private input"
    game.status = PAUSED
    game.state.choices[2] = "Pending move"
    journal = pages(game, turns)
    assert len(journal) == 3
    first, second, third = journal
    assert "A locked door." in first and "Turn 1" in first
    assert "Push" in first and "Pull" in first and "tie" in first
    assert "rolled" in first and "Might" in first and "need" in first
    assert "The hinges shriek." in first and "door opens" not in first
    assert "A rat!" in second and "Round 1" in second and "Round 2" in third
    assert "<@2>" in second and "Auto-defend" in second and "no move" in second
    for hidden in ("Private input", "Secret key", "Pending move", "Home again."):
        assert hidden not in "".join(journal)


def test_missing_old_item_does_not_break_other_turns_or_completed_ending(game):
    turns = [
        {"turn": 1, "scene": "door", "events": [{"kind": "found", "item": "gone"}]},
        {"turn": 2, "scene": "hall", "events": [{"kind": "text", "text": "x" * 2500}]},
    ]
    game.status, game.ending = FINISHED, "home"
    game.state = Adventure("test", 2, "port", turn=3, ending="home")
    journal = pages(game, turns)
    assert "unavailable" in journal[0] and "gone" not in journal[0]
    assert all(len(page) <= 900 for page in journal)
    assert all("Turn 2" in page for page in journal[1:-1])
    assert "".join(journal).count("x") == 2500
    assert "Safe" in journal[-1] and "Home again." in journal[-1]


@pytest.mark.asyncio
async def test_member_only_snapshot_navigation_and_no_game_writes(game, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from services.adventure_service import Player
    from views.adventure import presses, render

    game.players = [Player(1, "warrior"), Player(2, "mage", is_gone=True)]
    turns = [_play(game, {1: "push"}), _play(game, {1: rules.ATTACK})]
    turns.append(
        {
            "turn": game.state.turn,
            "scene": "hall",
            "events": [{"kind": "text", "text": "later result"}],
        }
    )
    game.thread_id = 123
    click = SimpleNamespace(
        user=SimpleNamespace(id=1), channel_id=123, guild_id=game.guild_id
    )
    painter = AsyncMock()
    monkeypatch.setattr(presses.service, "get", AsyncMock(return_value=game))
    read = AsyncMock(return_value=turns)
    monkeypatch.setattr(presses.service, "journal", read)
    for name in ("safe_defer", "safe_followup", "safe_edit"):
        monkeypatch.setattr(presses, name, AsyncMock(return_value=True))
    for status in (ACTIVE, PAUSED, FINISHED):
        game.status = status
        buttons = render.turn_buttons(game).children
        assert buttons[-1].label == "Journal" and buttons[0].label != "Journal"
    game.status = ACTIVE
    for who, place, guild in ((3, 123, 2), (2, 123, 2), (1, 3, 2), (1, 123, 8)):
        click.user.id, click.channel_id, click.guild_id = who, place, guild
        await presses.handle_press(painter, click, "journal:1")
        read.assert_not_awaited()
    click.channel_id, click.guild_id = 123, 2
    await presses.handle_press(painter, click, "journal:1")
    reply = presses.safe_followup.await_args.kwargs
    assert reply["ephemeral"]
    view = reply["view"]
    assert view.index == 1 and view.newer.disabled
    assert "later result" not in reply["embed"].description
    assert "automatically Defend" in reply["embed"].description
    for _ in range(2):
        await view.older.callback(click)
    assert view.index == 0 and view.older.disabled
    await view.newer.callback(click)
    assert view.index == 1
    painter.paint.assert_not_awaited()

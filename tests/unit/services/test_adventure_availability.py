"""Adventure cooldowns are combat rounds, not saved story turns."""

import random

import pytest

from services.adventure import rules, story
from services.adventure.state import Adventure
from services.adventure_service import ACTIVE, PAUSED, Game, Player
from views.adventure.render import sheet_embed, turn_embed


def _game(kind="mage"):
    tale = story.stories()["nightexpress"]
    state = rules.begin(tale, 2, [(1, kind), (2, "warrior")])
    state.scene = "engine"
    state.turn = 10
    state.heroes[0].moves = ["lucky_charm"]
    rules._enter(tale, state)
    game = Game(1, 1, 1, 1, tale.key, 2, "live", ACTIVE, 1, 0, state=state)
    game.players = [Player(1, kind), Player(2, "warrior")]
    return tale, game


def test_shared_timer_tracks_engine_even_after_restart_and_missed_picks():
    tale, game = _game()
    state = game.state
    dice = random.Random(7)
    rules.choose(tale, state, 1, rules.SPECIAL)
    rules.choose(tale, state, 1, rules.SPECIAL)
    assert "Selected: Fireball" in sheet_embed(game, 1).description
    assert not state.heroes[0].rest
    rules.resolve(tale, state, dice)
    game.status = PAUSED
    state = game.state = Adventure.from_json(state.to_json())
    game.status = ACTIVE
    for hint in ("round 5 (3 left)", "round 5 (2 left)", "next round (5)"):
        assert hint in sheet_embed(game, 1).description
        assert hint in turn_embed(game).description
        for move in (rules.SPECIAL, "lucky_charm"):
            with pytest.raises(rules.RuleError, match="round 5"):
                rules.choose(tale, state, 1, move)
        rules.choose(tale, state, 2, rules.DEFEND)
        rules.resolve(tale, state, dice)
    assert "special moves ready now" in sheet_embed(game, 1).description
    rules.choose(tale, state, 1, rules.SPECIAL)
    rules.choose(tale, state, 1, "lucky_charm")


def test_improvise_copies_short_cooldown_and_new_fight_resets_it():
    tale, game = _game("wanderer")
    state = game.state
    state.foe.seen = "lucky_charm"
    rules.choose(tale, state, 1, rules.SPECIAL)
    rules.resolve(tale, state, random.Random(9))
    text = sheet_embed(game, 1).description
    assert "copied move" in text
    assert "next round (3)" in text
    assert "no specials next round" in text
    assert "next 3 rounds" not in text
    rules._enter(tale, state)
    assert "ready now" in sheet_embed(game, 1).description
    rules.choose(tale, state, 1, rules.SPECIAL)


def test_no_false_ready_round_when_down_or_out_of_time():
    tale, game = _game()
    state = game.state
    state.foe.round = 16
    hero = state.heroes[0]
    hero.rest = 1
    assert "out for this fight" in sheet_embed(game, 1).description
    with pytest.raises(rules.RuleError, match="No more specials"):
        rules.choose(tale, state, 1, "lucky_charm")
    rules.choose(tale, state, 1, rules.ATTACK)
    hero.health = 0
    assert "Knocked out" in sheet_embed(game, 1).description
    with pytest.raises(rules.RuleError, match="knocked out"):
        rules.choose(tale, state, 1, rules.ATTACK)

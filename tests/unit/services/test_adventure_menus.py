"""The menu between scenes: what a story may offer, and what the rules do with it."""

from __future__ import annotations

import copy
import json
import random

import pytest

from services.adventure import recall, rules, simulation, story
from services.adventure.heroes import HEROES
from services.adventure.levels import LEVELS
from services.adventure.state import Adventure
from services.adventure.story import StoryError
from tests.unit.services.test_adventure_rules import _check_screen

# Saved by the bot as it was before there were menus (seeded play, a Warrior and a Mage).
BEFORE = json.loads(
    r"""{"aethermoor-fight": {"choices": {}, "ending": null, "events": [{"kind": "chosen", "label": "Ask the librarian for help", "option": "ask", "tie": true, "users": [1]}, {"bonus": 1, "die": 4, "first": null, "item": null, "kind": "roll", "low": 1, "other": null, "skill": "heart", "target": 12, "user": 1, "won": false}, {"kind": "text", "text": "\"Do you have a library card?\" You do not. She goes back to her book, and the floor shakes harder."}], "foe": {"calm": 0, "changed": false, "guarding": false, "health": 109, "key": "guardian", "most": 109, "open": 0, "round": 1, "seen": "", "status": {}, "winding_up": false}, "heroes": [{"health": 34, "is_gone": false, "kind": "warrior", "lowest": {}, "moves": [], "perks": {}, "rest": 0, "spell": 0, "status": {}, "user_id": 1}, {"health": 25, "is_gone": false, "kind": "mage", "lowest": {}, "moves": [], "perks": {}, "rest": 0, "spell": 0, "status": {}, "user_id": 2}], "items": ["key"], "level_key": 2, "scene": "guardian", "story": "aethermoor", "turn": 5, "version": 1}, "aethermoor-river": {"choices": {}, "ending": null, "events": [{"kind": "chosen", "label": "Calm the trader", "option": "trader", "tie": false, "users": [1, 2]}, {"bonus": 3, "die": 9, "first": null, "item": null, "kind": "roll", "low": 1, "other": null, "skill": "heart", "target": 11, "user": 1, "won": true}, {"kind": "text", "text": "He drinks, breathes, and talks. His brother rows a boat on the water below the city. \"Blow this,\" he says, \"and he will come.\""}, {"item": "whistle", "kind": "found"}], "foe": null, "heroes": [{"health": 34, "is_gone": false, "kind": "warrior", "lowest": {}, "moves": [], "perks": {}, "rest": 0, "spell": 0, "status": {}, "user_id": 1}, {"health": 25, "is_gone": false, "kind": "mage", "lowest": {}, "moves": [], "perks": {}, "rest": 0, "spell": 0, "status": {}, "user_id": 2}], "items": ["whistle"], "level_key": 2, "scene": "river", "story": "aethermoor", "turn": 2, "version": 1}, "mountain-fight": {"choices": {}, "ending": null, "events": [{"kind": "chosen", "label": "Hum, and listen to the answer", "option": "hum", "tie": false, "users": [1, 2]}, {"bonus": 7, "die": 10, "first": null, "item": "song", "kind": "roll", "low": 1, "other": null, "skill": "heart", "target": 13, "user": 1, "won": true}, {"kind": "text", "text": "You hum, and something behind the door hums the next line. You go on like that until you both reach the end."}, {"item": "lullaby", "kind": "found"}], "foe": {"calm": 0, "changed": false, "guarding": false, "health": 109, "key": "dragon", "most": 109, "open": 0, "round": 1, "seen": "", "status": {}, "winding_up": false}, "heroes": [{"health": 27, "is_gone": false, "kind": "warrior", "lowest": {}, "moves": [], "perks": {}, "rest": 0, "spell": 0, "status": {}, "user_id": 1}, {"health": 18, "is_gone": false, "kind": "mage", "lowest": {}, "moves": [], "perks": {}, "rest": 0, "spell": 0, "status": {}, "user_id": 2}], "items": ["song", "lullaby"], "level_key": 2, "scene": "dragon", "story": "mountain", "turn": 6, "version": 1}, "mountain-gallery": {"choices": {}, "ending": null, "events": [{"kind": "task", "label": "Talk to the mule", "users": [1, 2]}, {"bonus": 7, "die": 10, "first": null, "item": "song", "kind": "roll", "low": 1, "other": null, "skill": "heart", "target": 10, "user": 1, "won": true}, {"kind": "told", "text": "You tell the mule it is the bravest of all of you. It agrees, and walks."}, {"count": 1, "kind": "undone"}, {"amount": 3, "kind": "hurt_all"}, {"kind": "text", "text": "The bridge comes down with everybody on it. It swings against the other side like a ladder, and you climb out of the gorge one by one. The mule is already there."}], "foe": null, "heroes": [{"health": 31, "is_gone": false, "kind": "warrior", "lowest": {}, "moves": [], "perks": {}, "rest": 0, "spell": 0, "status": {}, "user_id": 1}, {"health": 22, "is_gone": false, "kind": "mage", "lowest": {}, "moves": [], "perks": {}, "rest": 0, "spell": 0, "status": {}, "user_id": 2}], "items": ["song"], "level_key": 2, "scene": "gallery", "story": "mountain", "turn": 3, "version": 1}}""",
)


def _way(key, goto, **more):
    return {
        "key": key,
        "label": key.title(),
        "emoji": "➡️",
        "win": {"text": "ok", "goto": goto},
        **more,
    }


def _raw():
    """camp → road → end, with everything a menu can offer after the camp."""
    fight = {
        "enemy": "rat",
        "win": {"text": "won", "goto": "onward"},
        "lose": {"text": "lost", "goto": "onward", "hurt": 2},
    }
    return {
        "title": "T",
        "emoji": "🏰",
        "teaser": "t",
        "minutes": "1",
        "start": "camp",
        "items": {
            "rope": {"label": "Rope", "emoji": "🪢"},
            "coin": {"label": "Coin", "emoji": "🪙"},
        },
        "enemies": {
            "rat": {
                "name": "Rat",
                "emoji": "🐀",
                "health": 10,
                "damage": 2,
                "wind_up": "w",
            }
        },
        "scenes": {
            "camp": {
                "title": "Camp",
                "text": "c",
                "options": [_way("go", "road")],
                "between": [
                    {
                        "kind": "find",
                        "title": "A dropped bag",
                        "about": "any time",
                        "text": "A bag.",
                        "gain": ["rope"],
                        "heal": 5,
                    },
                    {
                        "kind": "side",
                        "title": "A tinker",
                        "about": "a calm moment",
                        "scene": "tinker",
                    },
                    {
                        "kind": "enemy",
                        "title": "Rats",
                        "about": "too quiet",
                        "scene": "rats",
                    },
                ],
            },
            "tinker": {
                "title": "Tinker",
                "text": "t",
                "options": [
                    _way(
                        "trade",
                        "onward",
                        win={"text": "traded", "goto": "onward", "gain": ["coin"]},
                    )
                ],
            },
            "rats": {"title": "Rats", "text": "r", "fight": fight},
            "road": {"title": "Road", "text": "r", "options": [_way("walk", "gate")]},
            "gate": {"title": "Gate", "text": "g", "options": [_way("open", "end")]},
            "end": {
                "title": "End",
                "text": "e",
                "ending": {"key": "done", "title": "Done", "emoji": "🏁"},
            },
        },
    }


TALE = story.parse("tale", _raw())


def _begin(tale=TALE, *kinds):
    return rules.begin(tale, 2, list(enumerate(kinds or ("warrior",), 1)))


def _turn(state, choice=None, tale=TALE):
    if choice is None:
        choice = rules.ATTACK if state.foe else rules.options(tale, state)[0].key
    for hero in state.to_move:
        rules.choose(tale, state, hero.user_id, choice)
    rules.resolve(tale, state, random.Random(1))
    return [event["kind"] for event in state.events]


def _saved(state):
    return Adventure.from_json(json.loads(json.dumps(state.to_json())))


def test_without_a_choice_the_story_is_as_written():
    state = _begin()
    assert _turn(state) == ["chosen", "text"]
    assert (state.scene, state.onward, state.items) == ("road", "", [])


def test_nothing_is_the_story_as_written_too():
    state = _begin()
    assert rules.plan(TALE, state, story.NOTHING)
    assert _turn(state) == ["chosen", "text"]
    assert (state.scene, state.planned) == ("road", "")


def test_a_find_gives_what_the_file_says_and_the_story_goes_on():
    state = _begin()
    state.heroes[0].health = 10
    assert rules.plan(TALE, state, "A dropped bag")
    assert (state.scene, state.items, state.heroes[0].health) == (
        "camp",
        [],
        10,
    )  # not yet
    state = _saved(state)
    kinds = _turn(state)
    assert kinds == ["chosen", "text", "detour", "text", "found", "healed_all"]
    assert (state.scene, state.items, state.heroes[0].health) == ("road", ["rope"], 15)


def test_a_side_scene_is_played_and_then_the_party_goes_on():
    state = _begin()
    rules.plan(TALE, state, "A tinker")
    assert _turn(state) == ["chosen", "text", "detour"]
    state = _saved(state)
    assert (state.scene, state.onward) == ("tinker", "road")
    assert rules.fits(TALE, state) and not rules.menu(TALE, state)
    _turn(state)
    assert (state.scene, state.onward, state.items) == ("road", "", ["coin"])


@pytest.mark.parametrize("health", [1000, 1])
def test_an_enemy_is_fought_and_won_or_lost_leads_on(health):
    state = _begin()
    rules.plan(TALE, state, "Rats")
    _turn(state)
    assert state.scene == "rats" and state.foe.key == "rat"
    state.heroes[0].health = health
    for _ in range(40):
        if state.foe is None:
            break
        state = _saved(state)
        _turn(state)
    assert (state.scene, state.onward) == ("road", "")


@pytest.mark.parametrize(
    "title",
    [
        "",
        "rats",
        "Rats ",
        "a tinker",
        "tinker",
        "road",
        "rope",
        "end",
        "99",
        "A dropped bag\n",
    ],
)
def test_a_title_that_is_not_on_the_menu_is_refused(title):
    state = _begin()
    before = state.to_json()
    assert not rules.plan(TALE, state, title)
    assert state.to_json() == before


def test_a_scene_without_a_menu_takes_no_plan():
    state = _begin()
    _turn(state)
    assert not rules.plan(TALE, state, story.NOTHING)


def test_an_entry_that_needs_an_item_is_only_there_with_it():
    raw = _raw()
    raw["scenes"]["camp"]["between"][0]["needs"] = "coin"
    tale = story.parse("tale", raw)
    state = _begin(tale)
    assert not rules.plan(tale, state, "A dropped bag")
    state.planned = "A dropped bag"  # as if the bag of items changed afterwards
    assert _turn(state, tale=tale) == ["chosen", "text"]
    assert state.items == []


def test_an_empty_plan_is_not_saved_so_an_older_bot_can_read_it():
    assert not {"planned", "onward"} & set(_begin().to_json())


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (
            lambda r: r["scenes"]["camp"]["between"][0].update(kind="gift"),
            "side scene, an enemy or a find",
        ),
        (
            lambda r: r["scenes"]["camp"]["between"][0].update(title="Nothing"),
            "title of its own",
        ),
        (
            lambda r: r["scenes"]["camp"]["between"][0].update(title="a tinker"),
            "title of its own",
        ),
        (lambda r: r["scenes"]["camp"]["between"][0].update(about=""), "about line"),
        (lambda r: r["scenes"]["camp"]["between"][0].update(heal=9), "heals at most"),
        (lambda r: r["scenes"]["camp"]["between"][0].update(gain=["sword"]), "no item"),
        (
            lambda r: r["scenes"]["camp"]["between"][0].update(scene="tinker"),
            "has no scene",
        ),
        (lambda r: r["scenes"]["camp"]["between"][0].update(hurt=3), "unknown field"),
        (
            lambda r: r["scenes"]["camp"]["between"][1].update(scene="cellar"),
            "no scene",
        ),
        (
            lambda r: r["scenes"]["camp"]["between"][1].update(kind="enemy"),
            "a scene with a fight",
        ),
        (
            lambda r: r["scenes"]["camp"]["between"][2].update(kind="side"),
            "options or tasks",
        ),
        (
            lambda r: r["scenes"]["camp"]["between"][2].update(
                kind="side", scene="tinker"
            ),
            "one menu only",
        ),
        (
            lambda r: r["scenes"]["camp"]["between"][1].update(gain=["rope"]),
            "has no gain",
        ),
        (
            lambda r: r["scenes"]["camp"]["between"].extend(
                [r["scenes"]["camp"]["between"][0] | {"title": "B"}]
            ),
            "more than 3",
        ),
        (
            lambda r: r["scenes"]["tinker"]["options"][0]["win"].update(goto="road"),
            "every outcome of a detour",
        ),
        (
            lambda r: r["scenes"]["road"]["options"][0]["win"].update(goto="onward"),
            "on no menu",
        ),
        (
            lambda r: r["scenes"]["road"]["options"][0]["win"].update(goto="rats"),
            "only a menu leads to a detour",
        ),
        (
            lambda r: r["scenes"]["gate"].update(
                between=[
                    {"kind": "find", "title": "X", "about": "x", "text": "x", "heal": 1}
                ]
            ),
            "right before an ending",
        ),
        (
            lambda r: r["scenes"]["tinker"].update(
                between=[
                    {"kind": "find", "title": "X", "about": "x", "text": "x", "heal": 1}
                ]
            ),
            "have no menu",
        ),
    ],
)
def test_a_wrong_menu_is_refused(change, message):
    raw = copy.deepcopy(_raw())
    change(raw)
    with pytest.raises(StoryError, match=message):
        story.parse("tale", raw)


def test_a_detour_is_not_reached_by_the_story_itself():
    raw = _raw()
    raw["scenes"]["camp"]["options"].append(_way("sneak", "rats"))
    with pytest.raises(StoryError):
        story.parse("tale", raw)


# ------------------------------------------------- adventures from before


@pytest.mark.parametrize("name", sorted(BEFORE))
@pytest.mark.parametrize("directed", [False, True])
def test_an_adventure_from_before_the_menus_loads_and_finishes(name, directed):
    tale = story.stories()[name.split("-")[0]]
    state = Adventure.from_json(copy.deepcopy(BEFORE[name]))
    assert rules.fits(tale, state)
    dice = random.Random(3)
    for _ in range(100):
        if state.ending:
            break
        if directed and (open_ := rules.menu(tale, state)):
            rules.plan(tale, state, dice.choice(open_).title)
        for hero in state.to_move:
            choice = (
                rules.ATTACK
                if state.foe
                else dice.choice(rules.options(tale, state)).key
            )
            rules.choose(tale, state, hero.user_id, choice)
        rules.resolve(tale, state, dice)
        state = _saved(state)
        assert rules.fits(tale, state)
    assert state.ending in tale.endings


# ---------------------------------------------------------------- what came before


def test_the_journal_becomes_short_lines_without_members_or_numbers():
    state = _begin()
    turns = []
    rules.plan(TALE, state, "A dropped bag")
    _turn(state)
    turns.append({"scene": "camp", "events": state.events})
    turns.append({"scene": "gone", "events": state.events})
    turns.append({"scene": "road", "events": [{"kind": "text", "text": "x"}]})
    lines = recall.so_far(TALE, turns)
    assert lines == ["Camp: chose “Go”, came upon “A dropped bag”, got Rope."]
    assert recall.so_far(TALE, turns * 20, 3) == lines * 3
    assert recall.so_far(TALE, turns, 0) == []


def test_a_find_that_gives_nothing_new_is_left_out():
    raw = _raw()
    del raw["scenes"]["camp"]["between"][0]["heal"]
    tale = story.parse("tale", raw)
    state = _begin(tale)
    assert rules.plan(tale, state, "A dropped bag")
    state.items.append("rope")  # the party got one on the way out
    assert "A dropped bag" not in [e.title for e in rules.menu(tale, state)]
    assert _turn(state, tale=tale) == ["chosen", "text"]


# ------------------------------------------------- the written stories, directed


@pytest.mark.parametrize("key", sorted(story.stories()))
@pytest.mark.parametrize("size", [1, 4])
def test_every_story_ends_with_the_menus_in_use(key, size):
    """Something from every menu: always an ending, every screen fits."""
    tale = story.stories()[key]
    detours = {e.title for s in tale.scenes.values() for e in s.between}
    assert detours, "a written story has menus"
    seen = set()
    for seed in range(150):
        dice = random.Random(seed)
        party = [(uid, dice.choice(list(HEROES))) for uid in range(1, size + 1)]
        state = rules.begin(tale, dice.choice(list(LEVELS)), party)
        for _ in range(150):
            _check_screen(tale, state)
            assert rules.fits(tale, state)
            if state.ending:
                break
            if not state.planned and (open_ := rules.menu(tale, state)):
                rules.plan(tale, state, dice.choice(open_).title)
            for hero in state.to_move:
                if state.foe:
                    moves = [rules.ATTACK, rules.DEFEND, rules.TRICK]
                    moves += [] if hero.rest else [rules.SPECIAL]
                else:
                    moves = [o.key for o in rules.options(tale, state)]
                rules.choose(tale, state, hero.user_id, dice.choice(moves))
            rules.resolve(tale, state, dice)
            seen |= {e["title"] for e in state.events if e["kind"] == "detour"}
            state = _saved(state)
        assert state.ending in tale.endings
    assert seen == detours


@pytest.mark.parametrize(
    ("level", "learned", "party"),
    [(4, "master", ["mage"] * 4), (4, "skilled", ["wanderer"] * 4)],
)
def test_the_mountain_stays_winnable_after_both_added_fights(level, learned, party):
    """The goat and the imp on the way must not cost a weak party the dragon."""
    tale = story.stories()["mountain"]
    fights = {"A goat with opinions", "Noise in the coal bin"}

    def director(open_, _dice):
        return next((e.title for e in open_ if e.title in fights), story.NOTHING)

    def won(picks):
        played = [
            simulation.play(tale, level, party, learned, seed, picks)
            for seed in range(600)
        ]
        reached = [p.seen["dragon"] for p in played if "dragon" in p.seen]
        return sum(reached) / len(reached), played

    off, _ = won(None)
    directed, games = won(director)
    assert fights <= {title for p in games for title in p.detours}
    assert directed >= off - 0.05


@pytest.mark.parametrize("key", sorted(story.stories()))
@pytest.mark.parametrize("kind", ["side", "enemy", "find"])
def test_resume_written_stories_without_further_direction(key, kind):
    """Restart at each turn, including a queued plan and any resulting detour."""
    tale = story.stories()[key]
    state = rules.begin(tale, 2, [(1, "warrior"), (2, "mage")])
    pick = next(entry for entry in rules.menu(tale, state) if entry.kind == kind)
    assert rules.plan(tale, state, pick.title)
    entered = False
    for _ in range(150):
        state = _saved(state)
        assert rules.fits(tale, state)
        entered |= bool(state.onward)
        if state.ending:
            break
        _turn(state, tale=tale)
    assert state.ending in tale.endings
    assert entered is (kind != "find")
    assert not state.planned and not state.onward

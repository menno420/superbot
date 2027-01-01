"""The adventure rules and stories: pure, so tested without mocks."""

from __future__ import annotations

import copy
import json
import random

import pytest

from services.adventure import rules, story
from services.adventure.heroes import HEROES
from services.adventure.levels import LEVELS
from services.adventure.state import Adventure, Foe, Trained
from services.adventure_service import ACTIVE, FINISHED, Deeds, Game, Player
from services.fights.moves import OWN, TOUGH
from views.adventure.render import EVENT_LINES, event_text, sheet_embed, turn_buttons, turn_embed

STORIES = list(story.stories().values())


class Dice(random.Random):
    """Dice that always roll the same: 10 or less is a soft hit."""

    def __init__(self, die: int = 10, chance: float = 0.99) -> None:
        super().__init__(1)
        self.die, self.luck = die, chance

    def randint(self, a: int, b: int) -> int:
        return max(a, min(b, self.die))

    def random(self) -> float:
        return self.luck


def _tiny(**scenes) -> dict:
    return {
        "title": "Tiny",
        "emoji": "🧪",
        "teaser": "A test.",
        "minutes": "1 minute",
        "start": "door",
        "items": {"rope": {"label": "Rope", "emoji": "🪢"}},
        "enemies": {
            "rat": {
                "name": "Rat",
                "emoji": "🐀",
                "health": 20,
                "damage": 5,
                "wind_up": "It crouches.",
            },
        },
        "scenes": {
            "door": {
                "title": "Door",
                "text": "A door.",
                "options": [
                    {
                        "key": "push",
                        "label": "Push",
                        "emoji": "💪",
                        "check": {"skill": "might", "target": 12, "helped_by": "rope"},
                        "win": {"text": "Open.", "goto": "end", "gain": ["rope"]},
                        "fail": {"text": "Ouch.", "goto": "cellar", "hurt": 99},
                    },
                    {
                        "key": "wait",
                        "label": "Wait",
                        "emoji": "⏳",
                        "win": {"text": "You fall.", "goto": "cellar"},
                    },
                    {
                        "key": "climb",
                        "label": "Climb",
                        "emoji": "🪢",
                        "needs": "rope",
                        "win": {"text": "Up.", "goto": "end"},
                    },
                ],
            },
            "cellar": {
                "title": "Cellar",
                "text": "A rat.",
                "fight": {
                    "enemy": "rat",
                    "weakened_by": "rope",
                    "win": {"text": "Won.", "goto": "end"},
                    "lose": {"text": "Lost.", "goto": "bad"},
                },
            },
            "end": {
                "title": "End",
                "text": "Done.",
                "ending": {"key": "good", "title": "Good", "emoji": "🙂"},
            },
            "bad": {
                "title": "End",
                "text": "Done.",
                "ending": {"key": "bad", "title": "Bad", "emoji": "🙁"},
            },
            **scenes,
        },
    }


TINY = story.parse("tiny", _tiny())


def _begin(*heroes: str, level: int = 2) -> Adventure:
    return rules.begin(TINY, level, list(enumerate(heroes, 1)))


def _all_choose(state: Adventure, choice: str, dice: random.Random) -> None:
    for hero in state.to_move:
        rules.choose(TINY, state, hero.user_id, choice)
    rules.resolve(TINY, state, dice)


def _kinds(state: Adventure) -> list[str]:
    return [event["kind"] for event in state.events]


# ------------------------------------------------------------------ the stories


@pytest.mark.parametrize("tale", STORIES, ids=lambda s: s.key)
@pytest.mark.parametrize("size", [1, 2, 4])
def test_every_story_ends_and_every_screen_fits(tale, size):
    """Random play: always an ending, and nothing over Discord's limits."""
    reached = set()
    for seed in range(120):
        dice = random.Random(seed)
        party = [(uid, dice.choice(list(HEROES))) for uid in range(1, size + 1)]
        state = rules.begin(tale, dice.choice(list(LEVELS)), party)
        for _ in range(100):
            _check_screen(tale, state)
            assert rules.fits(tale, state)
            if state.ending:
                break
            for hero in state.to_move:
                if state.foe:
                    open_ = [rules.ATTACK, rules.DEFEND, rules.TRICK]
                    open_ += [] if hero.rest else [rules.SPECIAL]
                else:
                    open_ = [o.key for o in rules.options(tale, state)]
                rules.choose(tale, state, hero.user_id, dice.choice(open_))
            rules.resolve(tale, state, dice)
            state = Adventure.from_json(json.loads(json.dumps(state.to_json())))
        assert state.ending in tale.endings
        reached.add(state.ending)
    assert len(reached) >= 3


def _check_screen(tale, state):
    user_ids = {h.user_id: 10**18 + h.user_id for h in state.heroes}  # as long as real
    shown = copy.deepcopy(state)
    for hero in shown.heroes:
        hero.user_id = user_ids[hero.user_id]
    for event in shown.events:
        assert event["kind"] in EVENT_LINES
    game = Game(
        id=10**9,
        guild_id=1,
        channel_id=1,
        host_id=1,
        story_key=tale.key,
        level_key=state.level_key,
        pace_key="live",
        status=FINISHED if state.ending else ACTIVE,
        revision=1,
        shown=0,
        ending=state.ending,
        state=shown,
        players=[Player(h.user_id, h.kind) for h in shown.heroes],
    )
    embed = turn_embed(game, {h.user_id: Deeds(5, 1) for h in shown.heroes})
    assert len(embed.description) <= 4096
    view = turn_buttons(game)
    assert view is not None
    ids = [item.custom_id for item in view.children]
    assert len(set(ids)) == len(ids)
    assert all(len(i) <= 100 and i.startswith("adventure:") for i in ids)
    assert all(len(item.label) <= 80 for item in view.children)


def test_all_stories_fit_in_one_menu():
    assert len(STORIES) <= 25


def _scene(name: str, **change) -> dict:
    raw = _tiny()
    raw["scenes"][name] = {**raw["scenes"][name], **change}
    return raw


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (_tiny(lost=_tiny()["scenes"]["end"] | {"ending": {"key": "x", "title": "X", "emoji": "❌"}}), "nothing leads here"),
        (_tiny() | {"start": "nowhere"}, "no scene"),
        (_scene("cellar", fight={**_tiny()["scenes"]["cellar"]["fight"], "win": {"text": "", "goto": "door"}}), "circle"),
        (_scene("cellar", fight={**_tiny()["scenes"]["cellar"]["fight"], "enemy": "cat"}), "no enemy"),
        (_scene("door", options=[{"key": "a", "label": "A", "emoji": "🅰️", "needs": "rope", "win": {"text": "", "goto": "cellar"}}]), "every option needs an item"),
        (_scene("door", options=[{"key": "a", "label": "A", "emoji": "🅰️", "win": {"text": "", "goto": "cellar", "gain": ["sword"]}}]), "no item"),
        (_scene("door", options=[{"key": "a", "label": "A", "emoji": "🅰️", "check": {"skill": "luck", "target": 10}, "win": {"text": "", "goto": "cellar"}, "fail": {"text": "", "goto": "cellar"}}]), "no skill"),
        (_scene("door", options=[{"key": "a", "label": "A", "emoji": "🅰️", "check": {"skill": "wits", "target": 10}, "win": {"text": "", "goto": "cellar"}}]), "belong together"),
    ],
)
def test_a_broken_story_is_refused(raw, message):
    with pytest.raises(story.StoryError, match=message):
        story.parse("broken", raw)


# -------------------------------------------------------------------- a choice


def test_the_most_votes_win_and_the_best_of_them_rolls():
    state = _begin("mage", "warrior", "scout")
    rules.choose(TINY, state, 1, "push")
    rules.choose(TINY, state, 2, "push")
    rules.choose(TINY, state, 3, "wait")
    rules.resolve(TINY, state, Dice(6))
    roll = state.events[1]
    # Might +4 of the warrior, +2 because the mage helps: 12, exactly enough.
    assert (roll["user"], roll["bonus"], roll["won"]) == (2, 6, True)
    assert state.items == ["rope"]
    assert state.ending == "good"


def test_a_tie_is_decided_by_the_dice_and_says_so():
    state = _begin("mage", "warrior")
    rules.choose(TINY, state, 1, "push")
    rules.choose(TINY, state, 2, "wait")
    rules.resolve(TINY, state, Dice(1))
    assert state.events[0]["tie"]


def test_a_failed_choice_never_knocks_anybody_out():
    state = _begin("mage")
    _all_choose(state, "push", Dice(1))
    assert state.heroes[0].health == 1
    assert state.foe is not None


def test_level_and_item_move_the_chance():
    option = TINY.scenes["door"].options[0]
    chances = [rules.chance(_begin("warrior", level=n), option) for n in (1, 2, 3)]
    assert chances == [75, 65, 55]
    state = _begin("warrior")
    state.items.append("rope")
    assert rules.chance(state, option) == 85


def test_an_option_that_needs_an_item_is_hidden_and_refused():
    state = _begin("scout")
    assert "climb" not in [o.key for o in rules.options(TINY, state)]
    with pytest.raises(rules.RuleError):
        rules.choose(TINY, state, 1, "climb")
    state.items.append("rope")
    rules.choose(TINY, state, 1, "climb")


# --------------------------------------------------------------------- a fight


def _fight(*heroes: str) -> Adventure:
    state = _begin(*heroes)
    _all_choose(state, "wait", Dice())
    assert state.foe is not None
    return state


def test_big_hit_reports_each_target_and_keeps_old_maximum():
    state = _fight("warrior", "mage", "scout")
    state.foe.winding_up = True
    state.heroes[0].status[TOUGH] = 1
    state.heroes[1].health = 3
    rules.choose(TINY, state, 1, rules.ATTACK)
    rules.choose(TINY, state, 2, rules.ATTACK)
    rules.choose(TINY, state, 3, rules.DEFEND)
    rules.resolve(TINY, state, Dice(100))
    assert [h.health for h in state.heroes] == [26, 0, 28]
    saved = Adventure.from_json(json.loads(json.dumps(state.to_json())))
    hit = next(e for e in saved.events if e["kind"] == "big_hit")
    text = event_text([hit], TINY)
    assert "<@1> **8 damage**" in text
    assert "<@2> **11 damage**" in text
    assert "<@3>" not in text
    assert "Knocked out: <@2>" in text
    del hit["hits"]
    assert "up to 11 damage" in event_text([hit], TINY)


def test_story_damage_reports_actual_losses_at_one_hp():
    state = _begin("warrior", "mage")
    state.heroes[0].health = 1
    _all_choose(state, "push", Dice(1))
    assert [h.health for h in state.heroes] == [1, 1]
    hurt = next(e for e in state.events if e["kind"] == "hurt_all")
    text = event_text([hurt], TINY)
    assert "<@1> **0 HP**" in text
    assert "<@2> **24 HP**" in text
    del hurt["losses"]
    assert "up to 99 HP" in event_text([hurt], TINY)


def test_defending_stops_the_big_hit_and_attacking_does_not():
    state = _fight("warrior", "scout")
    state.foe.winding_up = True
    rules.choose(TINY, state, 1, rules.DEFEND)
    rules.choose(TINY, state, 2, rules.ATTACK)
    rules.resolve(TINY, state, Dice(1))
    assert state.heroes[0].health == HEROES["warrior"].health
    assert state.heroes[1].health < HEROES["scout"].health - 7


@pytest.mark.parametrize("hero", ["warrior", "scout"])
def test_shield_wall_and_trip_save_everybody_from_the_big_hit(hero):
    state = _fight(hero, "mage")
    state.foe.winding_up = True
    rules.choose(TINY, state, 1, rules.SPECIAL)
    rules.choose(TINY, state, 2, rules.ATTACK)
    rules.resolve(TINY, state, Dice(1))
    assert all(h.health == h.hero_class.health for h in state.heroes)
    assert not state.foe.winding_up


def test_mend_heals_and_a_special_move_has_to_rest():
    state = _fight("healer")
    state.heroes[0].health = 5
    _all_choose(state, rules.SPECIAL, Dice(1, chance=0.0))  # the rat only winds up
    assert state.heroes[0].health == 14  # three tenths of a healer's 30
    with pytest.raises(rules.RuleError, match="ready again in 3 rounds"):
        rules.choose(TINY, state, 1, rules.SPECIAL)
    for _ in range(3):
        _all_choose(state, rules.DEFEND, Dice(1, chance=0.0))
    rules.choose(TINY, state, 1, rules.SPECIAL)


def test_who_is_away_defends():
    state = _fight("warrior", "scout")
    rules.choose(TINY, state, 1, rules.ATTACK)
    rules.resolve(TINY, state, Dice(1))
    moves = {e["user"]: e["move"] for e in state.events if e["kind"] == "move"}
    assert moves == {1: rules.ATTACK, 2: rules.DEFEND}


def test_who_is_knocked_out_waits_and_gets_up_after_the_fight():
    state = _fight("warrior", "scout")
    state.heroes[1].health = 0
    assert [h.user_id for h in state.waiting_for] == [1]
    with pytest.raises(rules.RuleError, match="knocked out"):
        rules.choose(TINY, state, 2, rules.ATTACK)
    state.foe.health = 1
    _all_choose(state, rules.ATTACK, Dice())
    assert state.heroes[1].health > 0
    assert "Recovered after combat: <@2> **9 HP**" in event_text(state.events, TINY)
    assert state.ending == "good"


def test_losing_a_fight_goes_on_in_the_story():
    state = _fight("mage")
    state.heroes[0].health = 1
    state.foe.winding_up = True
    _all_choose(state, rules.ATTACK, Dice(1))
    assert "defeated" in _kinds(state)
    assert "Recovered after combat: <@1> **8 HP**" in event_text(state.events, TINY)
    assert state.ending == "bad"


def test_only_defending_ends_and_is_no_way_to_win():
    lost = 0
    for seed in range(60):
        dice, state = random.Random(seed), _fight("warrior")
        state.foe.health = state.foe.most = 50
        for _ in range(20):
            if state.foe is None:
                break
            _all_choose(state, rules.DEFEND, dice)
        lost += state.ending == "bad"
    assert lost > 50


def test_the_enemy_shows_its_guard_and_a_trick_gets_past():
    dealt = {}
    for move in (rules.ATTACK, rules.TRICK):
        state = _fight("scout")
        state.foe.guarding = True
        before = state.foe.health
        _all_choose(state, move, Dice(100))
        dealt[move] = before - state.foe.health
        assert not state.foe.guarding
    assert dealt[rules.TRICK] > 3 * dealt[rules.ATTACK]


def test_an_adventure_from_before_the_shared_fights_goes_on():
    state = _fight("mage")
    raw = state.to_json()
    del raw["foe"]["guarding"]
    raw["events"] = [
        {"kind": "move", "user": 1, "move": "attack", "damage": 5},
        {"kind": "move", "user": 1, "move": "special", "special": "mend", "healed": 9},
        {"kind": "hit", "enemy": "rat", "user": 1, "amount": 4, "down": False},
    ]
    old = Adventure.from_json(json.loads(json.dumps(raw)))
    assert event_text(old.events, TINY).count("\n") == 2
    _all_choose(old, rules.ATTACK, Dice())


def test_when_the_last_one_standing_leaves_the_fight_is_over():
    state = _fight("warrior", "scout")
    state.heroes[1].health = 0
    rules.leave(TINY, state, 1)
    assert state.foe is None
    assert [h.user_id for h in state.party] == [2]


def test_an_item_from_before_weakens_the_enemy():
    strong, weak = _begin("mage"), _begin("mage")
    weak.items.append("rope")
    for state in (strong, weak):
        _all_choose(state, "wait", Dice())
    assert weak.foe.most < strong.foe.most


def test_a_changed_story_is_noticed():
    state = _fight("mage")
    assert rules.fits(TINY, state)
    state.foe = Foe("cat", 1, 1)
    assert not rules.fits(TINY, state)
    state.scene = "gone"
    assert not rules.fits(TINY, state)


def test_every_hero_has_a_special_move_of_their_own():
    assert sorted(h.special for h in HEROES.values()) == sorted(OWN)


def test_a_party_has_one_to_four_heroes():
    for size in (0, 5):
        with pytest.raises(rules.RuleError):
            _begin(*["mage"] * size)


# ------------------------------------------------------- what players bring along


def _at_the_door(heroes, **bring):
    tale = story.parse("tiny", _tiny())
    return tale, rules.begin(tale, 2, heroes, **bring)


def test_training_raises_the_lowest_roll_and_the_chance():
    party = [(1, "mage")]  # no might at all, needs 12
    tale, plain = _at_the_door(party)
    _, trained = _at_the_door(party, trained={1: Trained({"might": 5})})
    push = rules.options(tale, plain)[0]
    assert rules.chance(plain, push) == 45
    assert rules.chance(trained, push) == 56  # 9 of the 16 faces that are left

    rules.choose(tale, trained, 1, "push")
    rules.resolve(tale, trained, Dice(1))
    rolled = next(e for e in trained.events if e["kind"] == "roll")
    assert (rolled["die"], rolled["low"]) == (5, 5)
    assert "from 5 to 20" in EVENT_LINES["roll"](rolled, tale)


def test_the_best_chance_rolls_not_the_highest_skill():
    # A trained mage beats an untrained scout at pushing.
    tale, state = _at_the_door(
        [(1, "scout"), (2, "mage")], trained={2: Trained({"might": 10})}
    )
    rules.choose(tale, state, 1, "push")
    rules.choose(tale, state, 2, "push")
    rules.resolve(tale, state, Dice(12))
    assert next(e for e in state.events if e["kind"] == "roll")["user"] == 2


def test_an_adventure_from_before_the_characters_goes_on():
    tale, state = _at_the_door([(1, "mage")])
    raw = state.to_json()
    for key in ("lowest", "spell", "perks", "moves", "status"):
        del raw["heroes"][0][key]
    old = Adventure.from_json(json.loads(json.dumps(raw)))
    assert rules.chance(old, rules.options(tale, old)[0]) == 45


def _in_a_fight(heroes, **bring):
    tale, state = _at_the_door(heroes, **bring)
    state.scene, state.foe = "cellar", Foe("rat", 200, 200)
    return tale, state


def _specials_used(tale, state, moves, dice):
    for user_id, move in moves.items():
        rules.choose(tale, state, user_id, move)
    rules.resolve(tale, state, dice)
    return {
        e["user"]: e["special"] for e in state.events if e["kind"] == "move" and "special" in e
    }


def test_the_wanderer_copies_a_friend_now_or_later():
    tale, state = _in_a_fight([(1, "wanderer"), (2, "healer")])
    both = {1: "special", 2: "special"}
    assert _specials_used(tale, state, both, Dice()) == {1: "mend", 2: "mend"}
    state.hero(1).rest = 0
    later = _specials_used(tale, state, {1: "special", 2: "attack"}, Dice())
    assert later == {1: "mend"}


def test_a_wanderer_alone_surprises():
    seen = set()
    for seed in range(40):
        tale, state = _in_a_fight([(1, "wanderer")])
        seen |= set(
            _specials_used(tale, state, {1: "special"}, random.Random(seed)).values()
        )
    assert seen == set(OWN) - {"improvise"}


def test_magic_makes_special_moves_stronger():
    hit = []
    for spell in (0, 3):
        tale, state = _in_a_fight([(1, "mage")], trained={1: Trained(spell=spell)})
        _specials_used(tale, state, {1: "special"}, Dice(5))
        hit.append(200 - state.foe.health)
    assert hit[1] - hit[0] == 3


def test_learned_moves_and_skills_come_along_and_survive_a_restart():
    perks = {"health": 20, "roll_might": 2, "hit": 50}
    has = Trained(perks=perks, moves=("poison_blade", "drain"))
    tale, state = _in_a_fight([(1, "mage"), (2, "scout")], trained={1: has})
    mage = state.hero(1)
    assert (mage.health, mage.most, state.hero(2).most) == (30, 30, 28)
    assert rules.skill_of(mage, "might") == 2
    with pytest.raises(rules.RuleError):
        rules.choose(tale, state, 2, "drain")  # the scout did not learn it
    assert _specials_used(tale, state, {1: "poison_blade", 2: "attack"}, Dice()) == {
        1: "poison_blade"
    }
    state = Adventure.from_json(json.loads(json.dumps(state.to_json())))
    assert state.foe.status == {"poison": 3}
    with pytest.raises(rules.RuleError, match="ready again"):
        rules.choose(tale, state, 1, "drain")
    before = state.foe.health
    _all_choose_in(tale, state, "defend")
    poison = next(e for e in state.events if e["kind"] == "poison")
    assert poison["amount"] == 10 and state.foe.health <= before - 10
    assert "Poison takes **10** from the" in event_text(state.events, tale)


def _all_choose_in(tale, state, move):
    for hero in state.to_move:
        rules.choose(tale, state, hero.user_id, move)
    rules.resolve(tale, state, Dice())


def test_poison_can_win_a_fight():
    tale, state = _in_a_fight([(1, "scout")])
    state.foe.health, state.foe.status = 3, {"poison": 1}
    state.foe.guarding = True  # so nobody hits anybody
    _all_choose_in(tale, state, "defend")
    assert state.foe is None
    kinds = [e["kind"] for e in state.events]
    assert kinds.index("poison") < kinds.index("beaten")


def test_a_sidestep_and_an_effect_do_not_outlive_the_fight():
    has = Trained(moves=("sidestep", "courage"))
    tale, state = _in_a_fight([(1, "scout")], trained={1: has})
    _specials_used(tale, state, {1: "sidestep"}, Dice())
    assert state.hero(1).health == state.hero(1).most
    assert "None" not in event_text(state.events, tale)
    state.hero(1).status = {"strong": 2}
    state.scene = "door"
    state.foe = None
    rules._enter(tale, state)
    state.scene = "cellar"
    rules._enter(tale, state)
    assert state.hero(1).status == {}


def test_a_failed_roll_may_get_a_second_try():
    class Rolls(Dice):
        faces = [2, 19]

        def randint(self, a, b):
            return self.faces.pop(0)

    lucky = {1: Trained(perks={"second_chance": 100})}
    tale, state = _at_the_door([(1, "mage")], trained=lucky)
    rules.choose(tale, state, 1, "push")
    rules.resolve(tale, state, Rolls())
    rolled = next(e for e in state.events if e["kind"] == "roll")
    assert (rolled["first"], rolled["die"], rolled["won"]) == (2, 19, True)
    assert "a second try after 2" in EVENT_LINES["roll"](rolled, tale)


# --------------------------------------------------------------- doing it together


_SKILLS = ("might", "agility", "wits", "heart")


def _team_tale(**rat) -> story.Story:
    raw = _tiny()
    raw["enemies"]["rat"] |= rat
    raw["scenes"]["door"] = {
        "title": "Bridge",
        "text": "It falls.",
        "together": {
            "hurt": 3,
            "tasks": [
                {
                    "key": skill,
                    "label": skill.title(),
                    "emoji": "🔧",
                    "check": {"skill": skill, "target": 10},
                    "win": f"{skill} good",
                    "fail": f"{skill} bad",
                }
                for skill in _SKILLS
            ],
            "win": {"text": "Over.", "goto": "end", "gain": ["rope"]},
            "fail": {"text": "Down.", "goto": "cellar"},
        },
    }
    return story.parse("team", raw)


TEAM = _team_tale()
_ALL = ("warrior", "scout", "mage", "healer")


def _together(heroes, picks, die, tale=TEAM, **bring):
    state = rules.begin(tale, 2, list(enumerate(heroes, 1)), **bring)
    for user_id, pick in enumerate(picks, 1):
        rules.choose(tale, state, user_id, pick)
    rules.resolve(tale, state, Dice(die))
    return state


def test_everybody_at_what_they_are_good_at_gets_across():
    state = _together(_ALL, _SKILLS, 6)  # 6 and 4 is enough
    assert state.ending == "good" and state.items == ["rope"]
    assert "hurt_all" not in _kinds(state)
    assert _kinds(state).count("roll") == 4


def test_four_of_the_same_pay_for_it():
    state = _together(["warrior"] * 4, _SKILLS, 6)
    won = [e["won"] for e in state.events if e["kind"] == "roll"]
    assert won == [True, False, False, False]
    assert state.foe is not None
    assert state.heroes[0].health == HEROES["warrior"].health - 9


def test_one_thing_may_go_wrong_with_three_or_more():
    # Two on the same task leave one undone.
    state = _together(_ALL, ["might", "agility", "wits", "might"], 6)
    assert next(e for e in state.events if e["kind"] == "undone")["count"] == 1
    assert state.ending == "good"
    assert state.heroes[0].health == HEROES["warrior"].health - 3
    # For two players it has to go right.
    assert _together(_ALL[:2], ["might", "might"], 20).foe is not None
    assert _together(_ALL[:2], ["might", "agility"], 6).ending == "good"
    # Alone there is one task, and who is away is not waited for.
    assert _together(["mage"], ["wits"], 6).ending == "good"
    assert _together(_ALL, ["might"], 6).ending == "good"


def test_who_is_not_good_at_it_rolls_twice_unless_trained_or_helped():
    def roll(heroes, picks, **bring):
        state = _together(heroes, picks, 15, **bring)
        return next(e for e in state.events if e["kind"] == "roll")

    assert roll(["mage"], ["might"])["other"] == 15
    assert roll(["wanderer"], ["might"])["other"] is None
    assert roll(["mage", "scout"], ["might", "might"])["other"] is None
    for has in (Trained({"might": 5}), Trained(perks={"roll_might": 2})):
        assert roll(["mage"], ["might"], trained={1: has})["other"] is None


def test_the_chance_on_a_task_is_that_of_the_best_hero():
    state = rules.begin(TEAM, 2, [(1, "warrior"), (2, "mage")])
    best = [rules.best_for(state, task) for task in rules.options(TEAM, state)]
    assert [(hero.kind, chance) for hero, chance in best] == [
        ("warrior", 75),
        ("warrior", 36),  # 60% twice
        ("mage", 75),
        ("warrior", 36),
    ]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda t: t["tasks"].pop(), "one task for every skill"),
        (lambda t: t["tasks"][0].update(key="wits"), "same key"),
        (lambda t: t["tasks"][0].update(win="x" * 201), "too long"),
        (lambda t: t["tasks"][0]["check"].update(target=30), "a target is"),
        (lambda t: t["fail"].update(goto="nowhere"), "no scene"),
    ],
)
def test_broken_tasks_are_refused(change, message):
    raw = _tiny()
    door = raw["scenes"]["door"]
    del door["options"]
    door["together"] = {
        "hurt": 1,
        "tasks": [
            {"key": s, "label": s, "emoji": "🔧", "check": {"skill": s, "target": 10},
             "win": "", "fail": ""}
            for s in _SKILLS
        ],
        "win": {"text": "", "goto": "end"},
        "fail": {"text": "", "goto": "cellar"},
    }
    story.parse("whole", raw)
    change(door["together"])
    with pytest.raises(story.StoryError, match=message):
        story.parse("broken", raw)


# ------------------------------------------------------- enemies with an answer


_HALF = {"text": "It stands up.", "wind_up": "Its tail!", "weak": "force", "strong": "magic"}


def _facing(heroes, health=200, **rat):
    tale = _team_tale(weak="magic", **rat)
    state = rules.begin(tale, 2, list(enumerate(heroes, 1)))
    state.scene, state.foe = "cellar", Foe("rat", health, 200)
    return tale, state


def test_it_heals_until_somebody_finds_the_answer():
    healed = {}
    for hero, move in (("warrior", "attack"), ("mage", "attack"), ("scout", "special")):
        tale, state = _facing([hero] * 4, 150, heals=0.1)
        for user_id in range(1, 5):
            rules.choose(tale, state, user_id, move)
        rules.resolve(tale, state, Dice())
        healed[hero] = sum(e["amount"] for e in state.events if e["kind"] == "regrows")
        assert ("opened" in _kinds(state)) == (hero != "warrior")
    assert healed == {"warrior": 20, "mage": 0, "scout": 0}  # magic, and a trip


def test_scales_help_until_it_is_open_and_close_again():
    tale, state = _facing(["warrior"] * 4, scales=0.5)

    def dealt():
        before = state.foe.health
        _all_choose_in(tale, state, "attack")
        return before - state.foe.health

    shut = dealt()
    state.foe.open = 2
    assert dealt() > 1.7 * shut
    assert state.foe.open == 1
    dealt()
    assert dealt() == shut


def test_poison_is_an_answer_too():
    tale, state = _facing(["warrior"] * 4, 150, heals=0.1)
    state.foe.status = {"poison": 2}
    _all_choose_in(tale, state, "defend")
    assert "regrows" not in _kinds(state) and state.foe.open == 2


def test_alone_its_answers_are_smaller():
    amounts = []
    for size in (1, 2, 3, 4):
        tale, state = _facing(["warrior"] * size, 100, heals=0.1)
        _all_choose_in(tale, state, "defend")
        amounts.append(next(e["amount"] for e in state.events if e["kind"] == "regrows"))
    assert amounts == [8, 14, 18, 20]


def test_half_way_it_has_another_weak_side_once():
    tale, state = _facing(["mage"], 105, scales=0.5, half=_HALF)
    enemy = tale.enemies["rat"]
    assert rules.sides(enemy, state.foe) == ("magic", "")
    _all_choose_in(tale, state, "special")
    assert _kinds(state).count("changes") == 1
    assert "It stands up." in event_text(state.events, tale)
    state = Adventure.from_json(json.loads(json.dumps(state.to_json())))
    assert rules.sides(enemy, state.foe) == ("force", "magic")
    assert state.foe.open == 0
    _all_choose_in(tale, state, "attack")
    assert "changes" not in _kinds(state)
    assert rules.fits(tale, state)


def test_a_fight_from_before_these_enemies_goes_on():
    tale, state = _facing(["mage"])
    raw = state.to_json()
    del raw["foe"]["open"], raw["foe"]["changed"]
    old = Adventure.from_json(json.loads(json.dumps(raw)))
    _all_choose_in(tale, old, "attack")


def test_an_enemy_that_heals_needs_a_weak_side():
    raw = _tiny()
    raw["enemies"]["rat"]["heals"] = 0.1
    with pytest.raises(story.StoryError, match="no weak side"):
        story.parse("broken", raw)


def test_every_level_is_harder_than_the_one_before():
    health = [_begin_fight(level).foe.most for level in LEVELS]
    assert health == sorted(set(health))
    option = TINY.scenes["door"].options[0]
    chances = [rules.chance(_begin("warrior", level=n), option) for n in LEVELS]
    assert chances == [75, 65, 55, 45]


def _begin_fight(level):
    state = _begin("mage", "warrior", level=level)
    _all_choose(state, "wait", Dice())
    return state


def test_hitting_back_on_the_weak_side_opens_it():
    opened = {}
    for hero in ("mage", "warrior"):
        tale, state = _facing([hero], scales=0.5)
        for seed in range(30):  # until it makes a normal attack
            _all_choose_with(tale, state, "defend", random.Random(seed))
            if any(e.get("back") for e in state.events):
                break
        opened[hero] = "opened" in _kinds(state)
    assert opened == {"mage": True, "warrior": False}


def _all_choose_with(tale, state, move, dice):
    state.foe.winding_up = state.foe.guarding = False
    for hero in state.to_move:
        hero.health = hero.most
        rules.choose(tale, state, hero.user_id, move)
    rules.resolve(tale, state, dice)


def test_it_does_not_heal_in_any_round_that_it_is_open():
    tale, state = _facing(["warrior"] * 4, 100, heals=0.1)
    state.foe.open = 2
    healed = []
    for _ in range(3):
        _all_choose_in(tale, state, "defend")
        healed.append("regrows" in _kinds(state))
    assert healed == [False, False, True]


def test_roll_shows_who_helped_and_legacy_totals():
    state = _begin("warrior", "mage")
    state.items.append("rope")
    _all_choose(state, "push", Dice(2))
    text = event_text(state.events, TINY)
    assert "2 rolled + 4 Might + 2 teamwork + 4 Rope" in text
    assert "Passed · 12** (need 12)" in text
    roll = next(e for e in state.events if e["kind"] == "roll")
    for key in ("team_bonus", "skill_bonus", "item_bonus"):
        del roll[key]
    assert "10 bonus, helped by the rope" in event_text([roll], TINY)


def test_tie_shows_both_plans_and_no_phantom_helper():
    state = _begin("warrior", "mage")
    rules.choose(TINY, state, 1, "push")
    rules.choose(TINY, state, 2, "wait")
    rules.resolve(TINY, state, Dice(6))
    text = event_text(state.events, TINY)
    assert "A tie" in text
    assert "Push" in text
    assert "Wait" in text
    assert "<@1>" in text
    assert "<@2>" in text
    assert "teamwork" not in text
    assert "All agree: 75% · With these votes: 65%" in text


@pytest.mark.parametrize("size", [2, 3, 4])
def test_partial_votes_use_the_actual_supporters(size):
    state = _begin("warrior", *(["mage"] * (size - 1)))
    for uid in range(2, size + 1):
        rules.choose(TINY, state, uid, "push")
    rules.resolve(TINY, state, Dice(6))
    saved = Adventure.from_json(json.loads(json.dumps(state.to_json())))
    roll = next(e for e in saved.events if e["kind"] == "roll")
    assert roll["agreed_odds"] == 65 + 10 * (size - 1)
    assert roll["actual_odds"] == 45 + 10 * (size - 2)


def test_later_rounds_keep_private_move_help_and_status():
    tale = story.stories()["nightexpress"]
    state = rules.begin(tale, 2, [(1, "mage"), (2, "warrior")])
    game = Game(1, 1, 1, 1, tale.key, 2, "live", ACTIVE, 1, 0, state=state)
    game.players = [Player(1, "mage"), Player(2, "warrior")]
    state.scene = "engine"
    state.items = ["oil"]
    rules._enter(tale, state)
    _all_choose_in(tale, state, rules.DEFEND)
    text = turn_embed(game).description
    assert "Round 2 · Choose separately" in text
    assert "Fireball ready" in text and "Waiting for" in text
    assert "Attack can stop" not in text and "oil can" not in text
    private = sheet_embed(game, 1).description
    assert "Defend stops it" in private and "oil can" in private
    assert "oil can" not in sheet_embed(game, 99).description
    assert any(b.label == "My moves & more" for b in turn_buttons(game).children)
    state.items.append("retired-item")
    assert "oil can" not in sheet_embed(game, 1).description


def test_second_chance_preview_counts_one_retry():
    state = _begin("warrior")
    state.party[0].perks[rules.SECOND_CHANCE] = 10
    push = rules.options(TINY, state)[0]
    # Need 8+. A first miss has a 10% chance of one fresh roll.
    assert rules.chance(state, push) == round(100 * (0.65 + 0.35 * 0.1 * 0.65))


def test_two_dice_task_retries_with_only_one_die():
    state = rules.begin(TEAM, 2, [(1, "warrior")])
    state.party[0].perks[rules.SECOND_CHANCE] = 10
    task = rules.options(TEAM, state)[1]
    _, chance = rules.best_for(state, task)
    assert chance == round(100 * (0.36 + 0.64 * 0.1 * 0.6))


def test_simultaneous_attacks_show_actual_health_and_auto_defend():
    state = _fight("mage", "warrior")
    rules.choose(TINY, state, 1, rules.DEFEND)
    rules.resolve(TINY, state, Dice())
    assert "Auto-defend" in event_text(state.events, TINY)
    state.foe.health = 1
    _all_choose(state, rules.ATTACK, Dice())
    text = event_text(Adventure.from_json(state.to_json()).events, TINY)
    assert "Rat HP: 1 → 0" in text
    assert "Party acted together" in text
    assert "Auto-defend" not in text


def test_phone_turns_explain_ready_actions_and_separate_final_check():
    tale = story.stories()["nightexpress"]
    state = rules.begin(tale, 2, [(1, "mage"), (2, "warrior")])
    game = Game(1, 1, 1, 1, tale.key, 2, "live", ACTIVE, 1, 0, state=state)
    assert "Odds assume everyone agrees" in turn_embed(game).description
    state.scene = "roof"
    state.choices = {1: "hatch", 2: "hatch"}
    assert "1/2 tasks covered" in turn_embed(game).description
    state.choices.clear()
    state.scene = "engine"
    state.items = ["oil"]
    rules._enter(tale, state)
    page = turn_embed(game)
    assert "106 → 74" in page.description
    assert "Fireball" in page.description
    assert "Defend stops it" in page.description
    assert "Shield wall" in page.description
    assert "nobody on your side" in page.description
    state.foe = None
    state.scene = "inspector"
    for uid in (1, 2):
        rules.choose(tale, state, uid, "slice")
    rules.resolve(tale, state, Dice(6))
    game.status, game.ending = FINISHED, state.ending
    ending = turn_embed(game)
    assert "Adventure complete · Cake at nine" in ending.title
    assert "Missed check · 9" in ending.description
    assert "6 rolled + 1 Heart + 2 teamwork" in ending.description
    assert "it fails" not in ending.description

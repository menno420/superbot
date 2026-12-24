"""The rules of a turn.

A turn is the same everywhere: everybody who plays chooses once, then
:func:`resolve` works it out. In a scene the most votes win and the best hero
for it rolls; in a fight everybody acts at the same time. So nobody waits for
the person before them, and playing alone needs no rules of its own.

What happened comes back as events: plain dictionaries with a ``kind``. The
screens (and later an AI storyteller) only read those. Nothing outside this
module rolls, hurts, gives or decides.
"""

from __future__ import annotations

import random
from collections import Counter
from typing import Any

from services.adventure.state import Adventure, Foe, Hero, Trained
from services.adventure.story import Option, Outcome, Scene, Story
from services.fights import engine, minds, words
from services.fights.engine import SPECIAL_REST
from services.fights.moves import (
    ATTACK,
    BIG_HIT,
    DEFEND,
    MOVES,
    SPECIAL,
    TRICK,
    WIND_UP,
)
from services.quiz.levels import EASY, HARD, NORMAL
from utils.skill_trees import SECOND_CHANCE, SHARED_LUCK

Event = dict[str, Any]

MAX_PARTY = 4
HELP_BONUS = 2  # per other hero who chose the same
ITEM_BONUS = 4

_TARGET = {EASY.key: -2, NORMAL.key: 0, HARD.key: 2}
_FOE_HEALTH = {EASY.key: 0.8, NORMAL.key: 1.1, HARD.key: 1.45}
_FOE_DAMAGE = {EASY.key: -1, NORMAL.key: 0, HARD.key: 2}
_PER_HERO = 1.15  # health for every hero after the first; a party also protects itself
_CROWD = 3  # from this many heroes on, a normal hit lands on two of them
_WEAKENED = 0.7
_CRITICAL = 0.1
_TIRED_AFTER = 16  # rounds; then the party has to give up


class RuleError(ValueError):
    """A choice that is not possible; the message is for the player."""


def begin(
    story: Story,
    level_key: int,
    party: list[tuple[int, str]],
    trained: dict[int, Trained] | None = None,
) -> Adventure:
    """A new adventure for these ``(member, hero)`` pairs."""
    if not 1 <= len(party) <= MAX_PARTY:
        raise RuleError(f"An adventure is for 1 to {MAX_PARTY} players.")
    party_ = []
    for uid, kind in party:
        has = (trained or {}).get(uid, Trained())
        hero = Hero(
            uid,
            kind,
            0,
            lowest=dict(has.lowest),
            spell=has.spell,
            perks=dict(has.perks),
            moves=list(has.moves),
        )
        hero.health = hero.most
        party_.append(hero)
    state = Adventure(
        story=story.key,
        level_key=level_key,
        scene=story.start,
        heroes=party_,
    )
    _enter(story, state)
    return state


def fits(story: Story, state: Adventure) -> bool:
    """Whether this adventure can go on in the story as it is now."""
    scene = story.scenes.get(state.scene)
    if scene is None or any(item not in story.items for item in state.items):
        return False
    if state.foe is None:
        return scene.fight is None
    return scene.fight is not None and scene.fight.enemy == state.foe.key


def options(story: Story, state: Adventure) -> list[Option]:
    """What the party can choose here, with what it carries."""
    scene = story.scenes[state.scene]
    return [o for o in scene.options if o.needs is None or o.needs in state.items]


def choose(story: Story, state: Adventure, user_id: int, choice: str) -> None:
    """Note one member's choice; they may change it until the turn is over."""
    hero = state.hero(user_id)
    if hero is None or hero.is_gone:
        raise RuleError("You are not in this adventure.")
    if state.ending is not None:
        raise RuleError("This adventure is over.")
    if state.foe is not None:
        if not hero.is_standing:
            raise RuleError("You are knocked out. After the fight you get up again.")
        if choice not in MOVES and choice not in hero.moves:
            raise RuleError("That is not possible here.")
        if hero.rest and (choice == SPECIAL or choice in hero.moves):
            raise RuleError(
                f"Your special move is ready again in {hero.rest} "
                f"{'round' if hero.rest == 1 else 'rounds'}.",
            )
    elif choice not in {o.key for o in options(story, state)}:
        raise RuleError("That is not possible here.")
    state.choices[user_id] = choice


def target(state: Adventure, option: Option) -> int:
    assert option.check is not None  # noqa: S101 — callers check
    return option.check.target + _TARGET[state.level.key]


def chance(state: Adventure, option: Option) -> int | None:
    """The chance in percent when the whole party chooses this."""
    if option.check is None:
        return None
    best, bonus, _ = _bonus(state, option, state.party)
    low = lowest(best, option.check.skill)
    return round(100 * _works(target(state, option) - bonus, low))


def lowest(hero: Hero, skill: str) -> int:
    """The lowest number this hero's d20 can show for a skill."""
    return max(1, min(20, hero.lowest.get(skill, 1)))


def _works(die: int, low: int) -> float:
    """The chance of at least *die* on a die from *low* to 20."""
    return max(0, min(21 - low, 21 - die)) / (21 - low)


def resolve(story: Story, state: Adventure, dice: random.Random) -> None:
    """End the turn with the choices that were made."""
    if state.ending is not None:
        raise RuleError("This adventure is over.")
    if not state.choices:
        raise RuleError("Nobody has chosen yet.")
    state.events = []
    scene = story.scenes[state.scene]
    if state.foe is not None:
        _fight_round(story, scene, state, dice)
    else:
        _decide(story, scene, state, dice)
    state.choices = {}
    state.turn += 1


def leave(story: Story, state: Adventure, user_id: int) -> None:
    """A member stops; the others go on without them."""
    hero = state.hero(user_id)
    if hero is None or hero.is_gone:
        raise RuleError("You are not in this adventure.")
    hero.is_gone = True
    state.choices.pop(user_id, None)
    fight = story.scenes[state.scene].fight
    if state.foe is not None and fight is not None and state.party:
        if not state.to_move:  # the last one on their feet left
            state.events = [{"kind": "defeated", "enemy": state.foe.key}]
            _end_fight(story, state, fight.lose)
            state.turn += 1


# ------------------------------------------------------------------- a choice


def _decide(story: Story, scene: Scene, state: Adventure, dice: random.Random) -> None:
    votes = Counter(state.choices.values())
    open_ = options(story, state)
    # An option can be gone when the story was changed during this turn.
    most = max(votes[o.key] for o in open_)
    tied = [o for o in open_ if votes[o.key] == most]
    option = dice.choice(tied)
    chosen_by = [uid for uid, key in state.choices.items() if key == option.key]
    state.events.append(
        {
            "kind": "chosen",
            "option": option.key,
            "label": option.label,
            "users": chosen_by,
            "tie": len(tied) > 1,
        },
    )
    outcome = option.win
    if option.check is not None and option.fail is not None:
        if not _roll(state, option, chosen_by, dice):
            outcome = option.fail
    _apply(story, state, outcome)


def _roll(
    state: Adventure,
    option: Option,
    chosen_by: list[int],
    dice: random.Random,
) -> bool:
    """The best of those who chose it tries; the others and an item help."""
    assert option.check is not None  # noqa: S101 — the caller looked
    able = [x for x in state.party if x.user_id in chosen_by] or state.party
    best, bonus, item = _bonus(state, option, able)
    low = lowest(best, option.check.skill)
    die = dice.randint(low, 20)
    needed = target(state, option)
    won = die + bonus >= needed
    first = None
    if not won and dice.random() * 100 < best.perks.get(SECOND_CHANCE, 0):
        first, die = die, dice.randint(low, 20)
        won = die + bonus >= needed
    state.events.append(
        {
            "kind": "roll",
            "user": best.user_id,
            "skill": option.check.skill,
            "die": die,
            "first": first,
            "low": low,
            "bonus": bonus,
            "target": needed,
            "item": item,
            "won": won,
        },
    )
    return won


def _bonus(
    state: Adventure,
    option: Option,
    able: list[Hero],
) -> tuple[Hero, int, str | None]:
    """Who tries it, with which bonus, and the item that helps."""
    check = option.check
    assert check is not None  # noqa: S101 — the callers looked
    item = check.helped_by if check.helped_by in state.items else None
    help_ = HELP_BONUS * (len(able) - 1) + (ITEM_BONUS if item else 0)
    needed = target(state, option) - help_

    def value(hero: Hero) -> tuple[float, int]:
        skill = skill_of(hero, check.skill)
        return _works(needed - skill, lowest(hero, check.skill)), skill

    best = max(able, key=value)
    return best, skill_of(best, check.skill) + help_, item


def skill_of(hero: Hero, skill: str) -> int:
    """What a hero adds to a roll: their own, and what the member learned."""
    return hero.hero_class.skills[skill] + hero.perks.get(f"roll_{skill}", 0)


def _apply(story: Story, state: Adventure, outcome: Outcome) -> None:
    """Carry out an outcome and go to its scene."""
    state.events.append({"kind": "text", "text": outcome.text})
    for item in outcome.lose:
        if item in state.items:
            state.items.remove(item)
            state.events.append({"kind": "lost", "item": item})
    for item in outcome.gain:
        if item not in state.items:
            state.items.append(item)
            state.events.append({"kind": "found", "item": item})
    if outcome.hurt:
        # A choice never knocks anybody out; that is what fights are for.
        for hero in state.party:
            hero.health = max(1, hero.health - outcome.hurt)
        state.events.append({"kind": "hurt_all", "amount": outcome.hurt})
    if outcome.heal:
        for hero in state.party:
            _heal(hero, outcome.heal)
        state.events.append({"kind": "healed_all", "amount": outcome.heal})
    state.scene = outcome.goto
    _enter(story, state)


def _heal(hero: Hero, amount: int) -> None:
    hero.health = min(hero.most, hero.health + amount)


def _enter(story: Story, state: Adventure) -> None:
    scene = story.scenes[state.scene]
    if scene.ending is not None:
        state.ending = scene.ending.key
    if scene.fight is None:
        return
    enemy = story.enemies[scene.fight.enemy]
    size = 1 + _PER_HERO * (len(state.party) - 1)
    health = enemy.health * size * _FOE_HEALTH[state.level.key]
    if scene.fight.weakened_by in state.items:
        health *= _WEAKENED
        state.events.append({"kind": "weakened", "item": scene.fight.weakened_by})
    state.foe = Foe(enemy.key, round(health), round(health))
    for hero in state.party:
        hero.rest, hero.status = 0, {}


# -------------------------------------------------------------------- a fight


def _fight_round(
    story: Story,
    scene: Scene,
    state: Adventure,
    dice: random.Random,
) -> None:
    fight, foe = scene.fight, state.foe
    assert fight is not None  # noqa: S101 — the caller looked
    assert foe is not None  # noqa: S101
    enemy = story.enemies[foe.key]
    acting = [hero for hero in state.party if hero.is_standing]
    fighters = [_fighter(state, hero) for hero in acting]
    against = engine.Fighter(
        _FOE,
        _FOE,
        foe.health,
        foe.most,
        enemy.damage + _FOE_DAMAGE[state.level.key],
        weak=enemy.weak,
        strong=enemy.strong,
        status=foe.status,
    )
    # Who did not choose keeps their guard up.
    acts = {
        hero.user_id: engine.act_of(state.choices.get(hero.user_id, DEFEND))
        for hero in acting
    }
    move = minds.monster(foe, dice)
    acts[_FOE] = engine.Act(move, _aims_at(acting, move, dice))
    did = engine.play_round(
        [*fighters, against],
        acts,
        dice,
        seen=foe.seen,
        first=_PARTY,
    )
    for hero, fighter in zip(acting, fighters, strict=True):
        hero.health, hero.rest = fighter.health, fighter.rest
        hero.status = fighter.status
    foe.health, foe.status = against.health, against.status
    made = [d.special for d in did if d.special and not d.improvised]
    foe.seen = made[-1] if made else foe.seen
    *heroes, its = did
    state.events += [
        {"kind": "move", "user": each.key, "enemy": foe.key, **words.event_of(each)}
        for each in heroes
    ]
    if foe.health <= 0 and not its.blows and not its.poison:
        state.events.append({"kind": "beaten", "enemy": foe.key})
        _end_fight(story, state, fight.win)
        return
    state.events += _foe_events(state, foe, its)
    if its.poison:
        state.events.append(
            {"kind": "poison", "enemy": foe.key, "amount": its.poison},
        )
    if foe.health <= 0:  # somebody hit back, or the poison worked
        state.events.append({"kind": "beaten", "enemy": foe.key})
        _end_fight(story, state, fight.win)
        return
    minds.after(foe, move, its.lost, dice)
    if foe.guarding:
        state.events.append({"kind": "guards", "enemy": foe.key})
    if not any(hero.is_standing for hero in state.party) or foe.round >= _TIRED_AFTER:
        state.events.append({"kind": "defeated", "enemy": foe.key})
        _end_fight(story, state, fight.lose)
        return
    foe.round += 1


_PARTY, _FOE = 0, -1  # sides; the enemy's key too, because members have a real id


def _fighter(state: Adventure, hero: Hero) -> engine.Fighter:
    kind = hero.hero_class
    fighter = engine.Fighter(
        hero.user_id,
        _PARTY,
        hero.health,
        hero.most,
        kind.hit,
        kind.special,
        hero.spell,
        hero.rest,
        critical=_CRITICAL + hero.perks.get(SHARED_LUCK, 0) / 100,
        kind=kind.kind,
        learned=tuple(hero.moves),
        status=hero.status,
    )
    return engine.with_perks(fighter, hero.perks)


def _aims_at(acting: list[Hero], move: str, dice: random.Random) -> tuple[int, ...]:
    ids = [hero.user_id for hero in acting]
    if move not in (ATTACK, TRICK):
        return tuple(ids)
    return tuple(dice.sample(ids, 2 if len(ids) >= _CROWD else 1))


def _foe_events(state: Adventure, foe: Foe, its: engine.Did) -> list[Event]:
    if its.lost:
        return [{"kind": "tripped", "enemy": foe.key}]
    if its.move == WIND_UP:
        return [{"kind": "wind_up", "enemy": foe.key}]
    down = {hero.user_id for hero in state.party if not hero.is_standing}
    if its.move == BIG_HIT:
        hit = [blow for blow in its.blows if blow.amount]
        return [
            {
                "kind": "big_hit",
                "enemy": foe.key,
                "amount": max((blow.amount for blow in hit), default=0),
                "users": [blow.target for blow in hit],
                "down": [blow.target for blow in hit if blow.target in down],
            },
        ]
    if its.blows and all(blow.how == engine.BLOCKED for blow in its.blows):
        return [{"kind": "blocked", "enemy": foe.key}]
    return [
        {
            "kind": "hit",
            "enemy": foe.key,
            "user": blow.target,
            "amount": blow.amount,
            "down": blow.target in down,
            "back": blow.back,
            "how": blow.how,
        }
        for blow in its.blows
    ]


def _end_fight(story: Story, state: Adventure, outcome: Outcome) -> None:
    state.foe = None
    for hero in state.party:
        # Losing a fight costs time and health, never the adventure.
        hero.health = max(hero.health, hero.most // 3)
    _apply(story, state, outcome)


__all__ = [
    "ATTACK",
    "DEFEND",
    "MAX_PARTY",
    "MOVES",
    "SPECIAL",
    "SPECIAL_REST",
    "TRICK",
    "RuleError",
    "begin",
    "chance",
    "choose",
    "fits",
    "leave",
    "lowest",
    "options",
    "resolve",
    "skill_of",
    "target",
]

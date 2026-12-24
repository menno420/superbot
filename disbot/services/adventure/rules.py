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

from services.adventure import heroes as h
from services.adventure.state import Adventure, Foe, Hero
from services.adventure.story import Option, Outcome, Scene, Story
from services.quiz.levels import EASY, HARD, NORMAL

Event = dict[str, Any]

ATTACK = "attack"
DEFEND = "defend"
SPECIAL = "special"
MOVES = (ATTACK, DEFEND, SPECIAL)

MAX_PARTY = 4
HELP_BONUS = 2  # per other hero who chose the same
ITEM_BONUS = 4
SPECIAL_REST = 3  # rounds

_TARGET = {EASY.key: -2, NORMAL.key: 0, HARD.key: 2}
_FOE_HEALTH = {EASY.key: 0.8, NORMAL.key: 1.0, HARD.key: 1.2}
_FOE_DAMAGE = {EASY.key: -1, NORMAL.key: 0, HARD.key: 1}
_PER_HERO = 1.15  # health for every hero after the first; a party also protects itself
_CROWD = 3  # from this many heroes on, a normal hit lands on two of them
_WEAKENED = 0.7
_WIND_UP_CHANCE = 0.35
_MOST_CALM_ROUNDS = 2  # then it winds up for sure: no fight without a choice
_BIG_HIT = 2.2
_MEND = 10
_TIRED_AFTER = 14  # rounds; then the party has to give up


class RuleError(ValueError):
    """A choice that is not possible; the message is for the player."""


def begin(
    story: Story,
    level_key: int,
    party: list[tuple[int, str]],
    lowest: dict[int, dict[str, int]] | None = None,
    spells: dict[int, int] | None = None,
) -> Adventure:
    """A new adventure for these ``(member, hero)`` pairs.

    *lowest* is per member and skill the lowest number their die can show: what
    they trained outside the story. *spells* is what each adds to a special move.
    """
    if not 1 <= len(party) <= MAX_PARTY:
        raise RuleError(f"An adventure is for 1 to {MAX_PARTY} players.")
    state = Adventure(
        story=story.key,
        level_key=level_key,
        scene=story.start,
        heroes=[
            Hero(
                uid,
                kind,
                h.HEROES[kind].health,
                lowest=dict((lowest or {}).get(uid, {})),
                spell=(spells or {}).get(uid, 0),
            )
            for uid, kind in party
        ],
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
        if choice not in MOVES:
            raise RuleError("That is not possible here.")
        if choice == SPECIAL and hero.rest:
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
    state.events.append(
        {
            "kind": "roll",
            "user": best.user_id,
            "skill": option.check.skill,
            "die": die,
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
        skill = hero.hero_class.skills[check.skill]
        return _works(needed - skill, lowest(hero, check.skill)), skill

    best = max(able, key=value)
    return best, best.hero_class.skills[check.skill] + help_, item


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
    hero.health = min(hero.hero_class.health, hero.health + amount)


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
        hero.rest = 0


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
    acting = [hero for hero in state.party if hero.is_standing]
    # Who did not choose keeps their guard up.
    moves = {hero.user_id: state.choices.get(hero.user_id, DEFEND) for hero in acting}
    specials = _specials(foe, acting, moves, dice)
    used = set(specials.values())
    for hero in acting:
        move = moves[hero.user_id]
        _act(state, foe, hero, move, specials.get(hero.user_id, ""), dice)
    if foe.health <= 0:
        state.events.append({"kind": "beaten", "enemy": foe.key})
        _end_fight(story, state, fight.win)
        return
    if h.TRIP in used:
        foe.winding_up = False
        foe.calm = 0
        state.events.append({"kind": "tripped", "enemy": foe.key})
    else:
        safe = {uid for uid, move in moves.items() if move == DEFEND}
        _enemy_turn(story, state, foe, acting, safe, h.GUARD in used, dice)
    if not any(hero.is_standing for hero in state.party) or foe.round >= _TIRED_AFTER:
        state.events.append({"kind": "defeated", "enemy": foe.key})
        _end_fight(story, state, fight.lose)
        return
    foe.round += 1


def _specials(
    foe: Foe,
    acting: list[Hero],
    moves: dict[int, str],
    dice: random.Random,
) -> dict[int, str]:
    """The special move everybody who uses one ends up making.

    Improvising copies what a friend does now or did last in this fight; without
    any example it is a surprise.
    """
    using = [hero for hero in acting if moves[hero.user_id] == SPECIAL]
    made = {hero.user_id: hero.hero_class.special for hero in using}
    examples = [key for key in made.values() if key != h.IMPROVISE]
    if examples:
        foe.seen = examples[-1]
    for user_id, key in made.items():
        if key == h.IMPROVISE:
            made[user_id] = foe.seen or dice.choice(
                [h.GUARD, h.TRIP, h.FIREBALL, h.MEND],
            )
    return made


def _act(
    state: Adventure,
    foe: Foe,
    hero: Hero,
    move: str,
    special: str,
    dice: random.Random,
) -> None:
    event: Event = {"kind": "move", "user": hero.user_id, "move": move}
    if move == SPECIAL:
        hero.rest = SPECIAL_REST
        event["special"] = special
        if hero.hero_class.special == h.IMPROVISE:
            event["improvised"] = True
    elif hero.rest:
        hero.rest -= 1
    damage = 0
    if move == ATTACK:
        damage = dice.randint(1, 6) + hero.hero_class.power
    elif move == SPECIAL and special == h.FIREBALL:
        damage = dice.randint(3, 8) + 4 * hero.hero_class.power + hero.spell
    elif move == SPECIAL and special == h.TRIP:
        damage = hero.hero_class.power + hero.spell
    elif move == SPECIAL and special == h.MEND:
        for other in state.party:
            if other.is_standing:
                _heal(other, _MEND + hero.spell)
        event["healed"] = _MEND + hero.spell
    if damage:
        foe.health = max(0, foe.health - damage)
        event["damage"] = damage
    state.events.append(event)


def _enemy_turn(
    story: Story,
    state: Adventure,
    foe: Foe,
    acting: list[Hero],
    safe: set[int],
    is_guarded: bool,
    dice: random.Random,
) -> None:
    normal = story.enemies[foe.key].damage + _FOE_DAMAGE[state.level.key]
    if foe.winding_up:
        foe.winding_up = False
        foe.calm = 0
        hit = [x for x in acting if x.user_id not in safe] if not is_guarded else []
        amount = round(normal * _BIG_HIT)
        for hero in hit:
            hero.health = max(0, hero.health - amount)
        state.events.append(
            {
                "kind": "big_hit",
                "enemy": foe.key,
                "amount": amount,
                "users": [x.user_id for x in hit],
                "down": [x.user_id for x in hit if not x.is_standing],
            },
        )
        return
    if foe.calm >= _MOST_CALM_ROUNDS or dice.random() < _WIND_UP_CHANCE:
        foe.winding_up = True
        state.events.append({"kind": "wind_up", "enemy": foe.key})
        return
    foe.calm += 1
    if is_guarded:
        state.events.append({"kind": "blocked", "enemy": foe.key})
        return
    for hero in dice.sample(acting, 2 if len(acting) >= _CROWD else 1):
        amount = max(1, normal + dice.randint(-1, 2))
        if hero.user_id in safe:
            amount = max(1, amount // 2)
        hero.health = max(0, hero.health - amount)
        state.events.append(
            {
                "kind": "hit",
                "enemy": foe.key,
                "user": hero.user_id,
                "amount": amount,
                "down": not hero.is_standing,
            },
        )


def _end_fight(story: Story, state: Adventure, outcome: Outcome) -> None:
    state.foe = None
    for hero in state.party:
        # Losing a fight costs time and health, never the adventure.
        hero.health = max(hero.health, hero.hero_class.health // 3)
    _apply(story, state, outcome)


__all__ = [
    "ATTACK",
    "DEFEND",
    "MAX_PARTY",
    "MOVES",
    "SPECIAL",
    "RuleError",
    "begin",
    "chance",
    "choose",
    "fits",
    "leave",
    "lowest",
    "options",
    "resolve",
    "target",
]

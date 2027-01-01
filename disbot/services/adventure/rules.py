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
from services.adventure.story import (
    FIND,
    NOTHING,
    ONWARD,
    Enemy,
    Entry,
    Option,
    Outcome,
    Scene,
    Story,
    Task,
    Together,
)
from services.fights import engine, minds, words
from services.fights.engine import SPECIAL_REST
from services.fights.moves import (
    ATTACK,
    BIG_HIT,
    DEFEND,
    MOVES,
    POISON,
    SPECIAL,
    TRICK,
    WIND_UP,
)
from utils.skill_trees import SECOND_CHANCE, SHARED_LUCK

Event = dict[str, Any]

MAX_PARTY = 4
HELP_BONUS = 2  # per other hero who chose the same
ITEM_BONUS = 4

GOOD_AT = 2  # with less than this, a task needs luck twice
_TRAINED = 5  # or a die that starts here
_SLIPS_FROM = 3  # with this many tasks, one may go wrong
_OPEN = 2  # rounds that an enemy is open after its weak side was hit
# How much of its healing and scales an enemy uses, by the size of the party. Who is
# alone can't have every answer.
_USES = {1: 0.4, 2: 0.7, 3: 0.9, 4: 1.0}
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
    if scene.is_detour != bool(state.onward):
        return False
    if state.onward and state.onward not in story.scenes:
        return False
    if state.foe is None:
        return scene.fight is None
    return scene.fight is not None and scene.fight.enemy == state.foe.key


def options(story: Story, state: Adventure) -> list[Option] | list[Task]:
    """What the party can choose here, with what it carries."""
    scene = story.scenes[state.scene]
    if scene.together is not None:
        return list(scene.together.tasks)
    return [o for o in scene.options if o.needs is None or o.needs in state.items]


def menu(story: Story, state: Adventure) -> list[Entry]:
    """What the Dungeon Master may put between this scene and the next one.

    A find that would give nothing new is left out.
    """
    scene = story.scenes.get(state.scene)
    if scene is None or state.ending is not None:
        return []
    held = set(state.items)
    return [
        e
        for e in scene.between
        if (e.needs is None or e.needs in held)
        and (e.kind != FIND or e.heal or not set(e.gain) <= held)
    ]


def plan(story: Story, state: Adventure, title: str) -> bool:
    """Note the Dungeon Master's choice; anything that is not on the menu is not.

    This changes only what comes when the party leaves the scene.
    """
    open_ = menu(story, state)
    if not open_ or title not in (NOTHING, *(entry.title for entry in open_)):
        return False
    state.planned = title
    return True


def special_round(hero: Hero, foe: Foe) -> int | None:
    """First usable round if combat continues. Adventure has no equipment focus."""
    ready = foe.round + hero.rest
    return ready if hero.is_standing and ready <= _TIRED_AFTER else None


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
        if choice == SPECIAL or choice in hero.moves:
            ready = special_round(hero, state.foe)
            if ready is None:
                raise RuleError(
                    "No more specials this fight. Pick Attack, Defend or Trick."
                )
            if ready != state.foe.round:
                unit = "round" if hero.rest == 1 else "rounds"
                raise RuleError(
                    f"Your special move is ready again in {hero.rest} {unit} "
                    f"(round {ready}). Pick Attack, Defend or Trick for now.",
                )
    elif choice not in {o.key for o in options(story, state)}:
        raise RuleError("That is not possible here.")
    state.choices[user_id] = choice


def target(state: Adventure, option: Option | Task) -> int:
    assert option.check is not None  # noqa: S101 — callers check
    return option.check.target + state.level.target


def chance(state: Adventure, option: Option) -> int | None:
    """The chance in percent when the whole party chooses this."""
    if option.check is None:
        return None
    best, bonus, _ = _bonus(state, option, state.party)
    low = lowest(best, option.check.skill)
    return _vote_odds(best, target(state, option) - bonus, low)


def _vote_odds(best: Hero, needed: int, low: int) -> int:
    single = _works(needed, low)
    return round(100 * _with_retry(best, single, single))


def _with_retry(hero: Hero, initial: float, single: float) -> float:
    """Second Chance retries a miss with one die, even after a two-die task."""
    retry = min(100, max(0, hero.perks.get(SECOND_CHANCE, 0))) / 100
    return initial + (1 - initial) * retry * single


def best_for(state: Adventure, task: Task) -> tuple[Hero, int]:
    """Who has the best chance to do a task alone, and that chance in percent."""

    def value(hero: Hero) -> tuple[float, int]:
        _, bonus, _ = _bonus(state, task, [hero])
        works = _works(target(state, task) - bonus, lowest(hero, task.check.skill))
        initial = works if is_good_at(hero, task.check.skill) else works * works
        return _with_retry(hero, initial, works), skill_of(hero, task.check.skill)

    best = max(state.party, key=value)
    return best, round(100 * value(best)[0])


def is_good_at(hero: Hero, skill: str) -> bool:
    """Born for it, or trained in it."""
    return skill_of(hero, skill) >= GOOD_AT or lowest(hero, skill) >= _TRAINED


def slips(tasks: int) -> int:
    """How many of so many tasks may go wrong."""
    return 1 if tasks >= _SLIPS_FROM else 0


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
        foe = state.foe
        before = foe.health
        _fight_round(story, scene, state, dice)
        # Keep the transition even when victory removes the foe from state.
        for event in state.events:
            if event["kind"] == "move":
                event.update(foe_before=before, foe_after=foe.health)
                break
    elif scene.together is not None:
        _do_together(story, scene.together, state, dice)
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
    open_ = [o for o in options(story, state) if isinstance(o, Option)]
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
            "other_votes": [
                {
                    "label": o.label,
                    "users": [u for u, k in state.choices.items() if k == o.key],
                }
                for o in open_
                if o.key != option.key and votes[o.key]
            ],
        },
    )
    outcome = option.win
    if option.check is not None and option.fail is not None:
        if not _roll(state, option, chosen_by, dice):
            outcome = option.fail
    _apply(story, state, outcome)


def _do_together(
    story: Story,
    both: Together,
    state: Adventure,
    dice: random.Random,
) -> None:
    """Every task that somebody took is tried; two on one task leave one undone."""
    needed = min(len(state.choices), len(both.tasks))
    tried = wrong = 0
    for task in both.tasks:
        chosen_by = [uid for uid, key in state.choices.items() if key == task.key]
        if not chosen_by:
            continue
        tried += 1
        state.events.append({"kind": "task", "label": task.label, "users": chosen_by})
        won = _roll(state, task, chosen_by, dice, alone=len(chosen_by) == 1)
        wrong += not won
        state.events.append({"kind": "told", "text": task.win if won else task.fail})
    if needed > tried:
        state.events.append({"kind": "undone", "count": needed - tried})
    wrong += needed - tried
    if wrong:
        _hurt(state, both.hurt * wrong)
    _apply(story, state, both.win if wrong <= slips(needed) else both.fail)


def _roll(
    state: Adventure,
    option: Option | Task,
    chosen_by: list[int],
    dice: random.Random,
    *,
    alone: bool = False,
) -> bool:
    """The best of those who chose it tries; the others and an item help.

    Who is *alone* at something they are not good at rolls twice and keeps the lower
    one. Help makes up for that.
    """
    assert option.check is not None  # noqa: S101 — the caller looked
    able = [x for x in state.party if x.user_id in chosen_by] or state.party
    best, bonus, item = _bonus(state, option, able)
    low = lowest(best, option.check.skill)
    die, other = dice.randint(low, 20), None
    if alone and not is_good_at(best, option.check.skill):
        other = dice.randint(low, 20)
        die, other = min(die, other), max(die, other)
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
            "other": other,
            "low": low,
            "bonus": bonus,
            "skill_bonus": skill_of(best, option.check.skill),
            "item_bonus": ITEM_BONUS if item else 0,
            "team_bonus": HELP_BONUS * (len(able) - 1),
            "target": needed,
            "item": item,
            "won": won,
        },
    )
    if isinstance(option, Option) and len(able) < len(state.party):
        state.events[-1].update(
            agreed_odds=chance(state, option),
            actual_odds=_vote_odds(best, needed - bonus, low),
        )
    return won


def _bonus(
    state: Adventure,
    option: Option | Task,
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
        _hurt(state, outcome.hurt)
    if outcome.heal:
        for hero in state.party:
            _heal(hero, outcome.heal)
        state.events.append({"kind": "healed_all", "amount": outcome.heal})
    state.scene = _next_scene(story, state, outcome.goto)
    _enter(story, state)


def _next_scene(story: Story, state: Adventure, goto: str) -> str:
    """Where the party goes now, with what the Dungeon Master put in between."""
    if goto == ONWARD:
        onward, state.onward = state.onward, ""
        return onward
    # Read from the menu as it is now: a story or a bag can have changed.
    entry = next((e for e in menu(story, state) if e.title == state.planned), None)
    state.planned = ""
    if entry is None:
        return goto
    state.events.append({"kind": "detour", "entry": entry.kind, "title": entry.title})
    if entry.kind != FIND:
        state.onward = goto
        return entry.scene
    state.events.append({"kind": "text", "text": entry.text})
    for item in entry.gain:
        if item not in state.items:
            state.items.append(item)
            state.events.append({"kind": "found", "item": item})
    if entry.heal:
        for hero in state.party:
            _heal(hero, entry.heal)
        state.events.append({"kind": "healed_all", "amount": entry.heal})
    return goto


def _hurt(state: Adventure, amount: int) -> None:
    """A choice never knocks anybody out; that is what fights are for."""
    losses = []
    for hero in state.party:
        before = hero.health
        hero.health = max(1, hero.health - amount)
        losses.append({"user": hero.user_id, "amount": before - hero.health})
    state.events.append({"kind": "hurt_all", "amount": amount, "losses": losses})


def _heal(hero: Hero, amount: int) -> None:
    hero.health = min(hero.most, hero.health + amount)


def _enter(story: Story, state: Adventure) -> None:
    scene = story.scenes[state.scene]
    if scene.ending is not None:
        state.ending = scene.ending.key
    if scene.fight is None:
        return
    enemy = story.enemies[scene.fight.enemy]
    size = 1 + state.level.per_hero * (len(state.party) - 1)
    health = enemy.health * size * state.level.health
    if scene.fight.weakened_by in state.items:
        before = round(health)
        health *= _WEAKENED
        state.events.append(
            {
                "kind": "weakened",
                "item": scene.fight.weakened_by,
                "before": before,
                "after": round(health),
            }
        )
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
    weak, strong = sides(enemy, foe)
    uses = _USES[min(len(state.party), MAX_PARTY)]
    against = engine.Fighter(
        _FOE,
        _FOE,
        foe.health,
        foe.most,
        enemy.damage + state.level.damage,
        armour=0.0 if foe.open else enemy.scales * uses,
        weak=weak,
        strong=strong,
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
        {
            "kind": "move",
            "user": each.key,
            "enemy": foe.key,
            "automatic": each.key not in state.choices,
            **words.event_of(each),
        }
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
    found = its.lost or bool(its.poison) or bool(foe.status.get(POISON))
    found = found or any(blow.felt == "weak" for did_ in heroes for blow in did_.blows)
    # Hitting back counts too.
    kinds = {fighter.key: fighter.kind for fighter in fighters}
    found = found or any(blow.back and kinds[blow.target] == weak for blow in its.blows)
    _show_its_answers(state, enemy, foe, found=found, uses=uses)
    minds.after(foe, move, its.lost, dice)
    if foe.guarding:
        state.events.append({"kind": "guards", "enemy": foe.key})
    if not any(hero.is_standing for hero in state.party) or foe.round >= _TIRED_AFTER:
        state.events.append({"kind": "defeated", "enemy": foe.key})
        _end_fight(story, state, fight.lose)
        return
    foe.round += 1


def sides(enemy: Enemy, foe: Foe) -> tuple[str, str]:
    """What it is weak and strong against now."""
    now = enemy.half if foe.changed and enemy.half else enemy
    return now.weak, now.strong


def _show_its_answers(
    state: Adventure,
    enemy: Enemy,
    foe: Foe,
    *,
    found: bool,
    uses: float,
) -> None:
    """Its healing and scales, unless somebody *found* the answer to them."""
    if (enemy.scales or enemy.heals) and found and not foe.open:
        state.events.append({"kind": "opened", "enemy": foe.key})
    was_open = found or foe.open > 0  # also in the last round of it
    foe.open = _OPEN if found else max(0, foe.open - 1)
    if enemy.half and not foe.changed and foe.health * 2 <= foe.most:
        # Before it heals: this happens once, and it starts closed.
        foe.changed, foe.open = True, 0
        state.events.append({"kind": "changes", "enemy": foe.key})
    elif enemy.heals and not was_open and foe.health < foe.most:
        amount = max(1, round(foe.most * enemy.heals * uses))
        amount = min(amount, foe.most - foe.health)
        foe.health += amount
        state.events.append({"kind": "regrows", "enemy": foe.key, "amount": amount})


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
                "hits": [{"user": b.target, "amount": b.amount} for b in hit],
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
    recovered = []
    for hero in state.party:
        # Losing a fight costs time and health, never the adventure.
        before = hero.health
        hero.health = max(hero.health, hero.most // 3)
        if hero.health > before:
            recovered.append({"user": hero.user_id, "amount": hero.health - before})
    if recovered:
        # Keep recovery on the existing victory or defeat, before story effects.
        state.events[-1]["recovered"] = recovered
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
    "best_for",
    "chance",
    "choose",
    "fits",
    "is_good_at",
    "leave",
    "lowest",
    "menu",
    "options",
    "plan",
    "resolve",
    "sides",
    "skill_of",
    "slips",
    "special_round",
    "target",
]

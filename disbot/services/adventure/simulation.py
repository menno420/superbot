"""Plays an adventure by itself, with the real rules, to know its odds.

``tools/game_sim/adventure_sim.py`` prints what the numbers of the written stories
do. :mod:`services.adventure.inventor` lets a story that an AI wrote be played
hundreds of times before a member sees it. Its player thinks: it defends against a
big hit, tricks a raised guard and looks for the weak side.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass

from services.adventure import rules, state, story
from services.fights.moves import POISON, SPECIALS
from utils import skill_trees

# What the learned moves of a master are for; everybody brings another three.
_BRINGS = (
    ("drain", "courage", "poison_blade"),
    ("heavy_blow", "lightning", "second_wind"),
    ("poison_blade", "stone_skin", "weak_spot"),
    ("lightning", "courage", "heavy_blow"),
)


def trained(learned: str, number: int) -> state.Trained:
    """Somebody new, after about three months, or with everything."""
    if learned == "new":
        return state.Trained()
    rings, low, spell = (1, 4, 2) if learned == "skilled" else (3, 9, 7)
    ranks = {
        skill.key: skill.most
        for skill in skill_trees.SKILLS.values()
        if skill.ring < rings
    }
    skills = ("might", "agility", "wits", "heart")
    moves = _BRINGS[number % 4]
    return state.Trained(
        dict.fromkeys(skills, low),
        spell,
        skill_trees.perks(ranks),
        moves if learned == "master" else moves[:1],
    )


def _special(
    foe: state.Foe, hero: state.Hero, weak: str, hurt: bool, shut: bool
) -> str:
    """The best special move now; empty when another move is better."""
    own = hero.hero_class.special
    best, value = "", 0.0
    for key in (own, *hero.moves):
        move = SPECIALS[key]
        worth = move.hit * (1.3 if move.kind == weak else 1)
        worth += 1.5 if (move.mends or move.heals) and hurt else 0
        worth += 0.8 if (move.puts or move.gives) and foe.health > foe.most / 3 else 0
        worth += 1.5 if shut and (move.trips or move.puts == POISON) else 0
        worth += 1 if shut and move.kind == weak else 0
        if worth > max(value, 1.2):
            best, value = rules.SPECIAL if key == own else key, worth
    return best


def _fight_move(tale: story.Story, adventure: state.Adventure, hero: state.Hero) -> str:
    foe = adventure.foe
    assert foe is not None  # noqa: S101
    special = hero.hero_class.special
    if foe.winding_up:
        if special in ("guard", "trip") and not hero.rest:
            return rules.SPECIAL
        return rules.DEFEND
    if foe.guarding:
        return rules.TRICK
    enemy = tale.enemies[foe.key]
    weak, _ = rules.sides(enemy, foe)
    shut = bool(enemy.heals or enemy.scales) and not foe.open
    hurt = any(h.health < h.most * 0.65 for h in adventure.party)
    if not hero.rest:
        found = _special(foe, hero, weak, hurt, shut)
        if found:
            return found
    return rules.ATTACK


def _tasks(tale: story.Story, adventure: state.Adventure) -> dict[int, str]:
    """Everybody a different task, the best chances first."""
    left, picks = list(rules.options(tale, adventure)), {}
    heroes = list(adventure.party)
    while heroes and left:
        chances = [
            (_chance(adventure, task, hero), n, m)
            for n, task in enumerate(left)
            for m, hero in enumerate(heroes)
        ]
        _, n, m = max(chances)
        picks[heroes.pop(m).user_id] = left.pop(n).key
    return picks


def _chance(adventure: state.Adventure, task: story.Task, hero: state.Hero) -> float:
    alone = state.Adventure("", adventure.level_key, "", heroes=[hero])
    alone.items = adventure.items
    return rules.best_for(alone, task)[1]


@dataclass(frozen=True)
class Played:
    """One adventure from the first scene to an ending."""

    rounds: int  # of fighting
    seen: dict[str, bool]  # each fight and task scene: whether it went well
    ending: str
    turns: int
    detours: tuple[str, ...] = ()  # titles of what the Dungeon Master put in


# Stands in for the Dungeon Master: gets the open menu, gives back a title.
Director = Callable[[list[story.Entry], random.Random], str]


def play(
    tale: story.Story,
    level: int,
    party: list[str],
    learned: str,
    seed: int,
    director: Director | None = None,
) -> Played:
    """Play a story once; the seed decides everything.

    Without a *director* nothing is put between the scenes, as when the AI is off.
    """
    dice = random.Random(seed)  # noqa: S311
    its_dice = random.Random(~seed)  # noqa: S311
    detours: list[str] = []
    has = {n: trained(learned, n) for n in range(1, len(party) + 1)}
    adventure = rules.begin(tale, level, list(enumerate(party, 1)), has)
    rounds = 0
    seen: dict[str, bool] = {}
    while adventure.ending is None:
        where = adventure.scene
        scene = tale.scenes[where]
        open_ = rules.menu(tale, adventure)
        if director and open_ and not adventure.planned:
            rules.plan(tale, adventure, director(open_, its_dice))
        if adventure.foe:
            rounds += 1
            for hero in adventure.to_move:
                move = _fight_move(tale, adventure, hero)
                rules.choose(tale, adventure, hero.user_id, move)
        elif scene.together:
            for user_id, key in _tasks(tale, adventure).items():
                rules.choose(tale, adventure, user_id, key)
        else:
            pick = dice.choice(rules.options(tale, adventure)).key
            for hero in adventure.to_move:
                rules.choose(tale, adventure, hero.user_id, pick)
        rules.resolve(tale, adventure, dice)
        detours += [e["title"] for e in adventure.events if e["kind"] == "detour"]
        for event in adventure.events:
            if event["kind"] in ("beaten", "defeated"):
                seen[where] = event["kind"] == "beaten"
        if scene.together:
            seen[where] = any(
                e["kind"] == "text" and e["text"] == scene.together.win.text
                for e in adventure.events
            )
    turns = adventure.turn - 1
    return Played(rounds, seen, adventure.ending, turns, tuple(detours))


__all__ = ["Director", "Played", "play", "trained"]

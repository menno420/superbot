"""How often a party wins, per story, level, party and what it learned.

    python tools/game_sim/adventure_sim.py [runs]

Added 2026-12-24 with the adventure engine, to choose its numbers. It plays the
real rules, so it cannot drift from the game. Delete it if it proves unreliable.
"""

from __future__ import annotations

import random
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2] / "disbot"))

from services.adventure import rules, state, story  # noqa: E402
from services.adventure.levels import LEVELS  # noqa: E402
from services.fights.moves import POISON, SPECIALS  # noqa: E402
from utils import skill_trees  # noqa: E402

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


def _chance(adventure: state.Adventure, task, hero: state.Hero) -> float:
    alone = state.Adventure("", adventure.level_key, "", heroes=[hero])
    alone.items = adventure.items
    return rules.best_for(alone, task)[1]


def play(tale: story.Story, level: int, party: list[str], learned: str, seed: int):
    dice = random.Random(seed)  # noqa: S311
    has = {n: trained(learned, n) for n in range(1, len(party) + 1)}
    adventure = rules.begin(tale, level, list(enumerate(party, 1)), has)
    rounds, seen = 0, {}
    while adventure.ending is None:
        where = adventure.scene
        scene = tale.scenes[where]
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
        for event in adventure.events:
            if event["kind"] in ("beaten", "defeated"):
                seen[where] = event["kind"] == "beaten"
        if scene.together:
            seen[where] = adventure.events[-1] and any(
                e["kind"] == "text" and e["text"] == scene.together.win.text
                for e in adventure.events
            )
    return rounds, seen


PARTIES = (
    ["warrior"],
    ["scout"],
    ["mage"],
    ["healer"],
    ["wanderer"],
    ["warrior", "mage"],
    ["warrior", "warrior"],
    ["warrior", "scout", "mage", "healer"],
    ["warrior"] * 4,
    ["scout"] * 4,
    ["mage"] * 4,
    ["healer"] * 4,
    ["wanderer"] * 4,
)


def _percent(won: list[bool]) -> str:
    return f"{100 * sum(won) // len(won)}%" if won else "-"


def _row(job: tuple[str, int, list[str], str, int]) -> str:
    key, level, party, learned, runs = job
    tale = story.stories()[key]
    won: dict[str, list[bool]] = defaultdict(list)
    rounds = 0
    for seed in range(runs):
        took, seen = play(tale, level, party, learned, seed)
        rounds += took
        for where, good in seen.items():
            won[where].append(good)
    name = (
        " + ".join(party)
        if len(set(party)) == len(party)
        else f"{len(party)} {party[0]}s"
    )
    cells = "  ".join(
        f"{where} {_percent(won[where]):>4}"
        for where, scene in tale.scenes.items()
        if scene.fight or scene.together
    )
    return f"{LEVELS[level].label:7}{learned:8}{name:34}{cells}  ({rounds / runs:.0f} rounds)"


def main() -> None:
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    plans = ((2, "new"), (3, "new"), (3, "skilled"), (4, "skilled"), (4, "master"))
    with ProcessPoolExecutor(5) as pool:
        for tale in story.stories().values():
            print(f"\n{tale.title}: how often it went well")
            jobs = [
                (tale.key, level, party, learned, runs)
                for level, learned in plans
                for party in PARTIES
            ]
            for line in pool.map(_row, jobs):
                print(line)


if __name__ == "__main__":
    main()

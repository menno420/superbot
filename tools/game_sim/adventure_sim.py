"""How often a party wins, per story, level, party and what it learned.

    python tools/game_sim/adventure_sim.py [runs]            every row, AI off
    python tools/game_sim/adventure_sim.py [runs] --menus    what the menus change

``--menus`` plays each story with a Dungeon Master that puts nothing between the
scenes (as with the AI off), picks anything, always the hardest or always the
kindest, and prints how often the biggest fight is won with each.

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

from services.adventure import story  # noqa: E402
from services.adventure.levels import LEVELS  # noqa: E402
from services.adventure.simulation import Director, play  # noqa: E402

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
PLANS = ((2, "new"), (3, "new"), (3, "skilled"), (4, "skilled"), (4, "master"))


def _any(menu: list[story.Entry], dice: random.Random) -> str:
    return dice.choice([story.NOTHING, *(entry.title for entry in menu)])


def _first_of(*kinds: str) -> Director:
    def pick(menu: list[story.Entry], _dice: random.Random) -> str:
        for kind in kinds:
            for entry in menu:
                if entry.kind == kind:
                    return entry.title
        return story.NOTHING

    return pick


DIRECTORS: dict[str, Director | None] = {
    "off": None,
    "any": _any,
    "hardest": _first_of(story.ENEMY, story.SIDE),
    "kindest": _first_of(story.FIND, story.SIDE),
}


def _percent(won: list[bool]) -> str:
    return f"{100 * sum(won) // len(won)}%" if won else "-"


def _row(job: tuple[str, int, list[str], str, int]) -> str:
    key, level, party, learned, runs = job
    tale = story.stories()[key]
    won: dict[str, list[bool]] = defaultdict(list)
    rounds = 0
    for seed in range(runs):
        played = play(tale, level, party, learned, seed)
        rounds += played.rounds
        for where, good in played.seen.items():
            won[where].append(good)
    name = (
        " + ".join(party)
        if len(set(party)) == len(party)
        else f"{len(party)} {party[0]}s"
    )
    cells = "  ".join(
        f"{where} {_percent(won[where]):>4}"
        for where, scene in tale.scenes.items()
        # A detour is never played with the AI off; see --menus.
        if (scene.fight or scene.together) and not scene.is_detour
    )
    return f"{LEVELS[level].label:7}{learned:8}{name:34}{cells}  ({rounds / runs:.0f} rounds)"


def _big_fight(tale: story.Story) -> str:
    """The scene of the strongest enemy that the story itself leads to."""
    fights = [s for s in tale.scenes.values() if s.fight and not s.is_detour]
    return max(fights, key=lambda s: tale.enemies[s.fight.enemy].health).key


def _menu_row(job: tuple[str, int, str, str, int]) -> tuple[str, set[str]]:
    """One story, plan and Dungeon Master over every party."""
    key, level, learned, director, runs = job
    tale = story.stories()[key]
    boss = _big_fight(tale)
    rates, endings, turns, detours = [], set(), 0, 0
    for party in PARTIES:
        won = []
        for seed in range(runs):
            played = play(tale, level, party, learned, seed, DIRECTORS[director])
            endings.add(played.ending)
            turns += played.turns
            detours += len(played.detours)
            if boss in played.seen:
                won.append(played.seen[boss])
        rates.append(100 * sum(won) / len(won))
    games = runs * len(PARTIES)
    return (
        f"| {tale.title} | {LEVELS[level].label}, {learned} | {director} "
        f"| {sum(rates) / len(rates):.1f}% | {min(rates):.0f}% "
        f"| {detours / games:.2f} | {turns / games:.1f} |"
    ), endings


def menus(pool: ProcessPoolExecutor, runs: int) -> None:
    print(
        "| Story | Level, learned | Dungeon Master | Big fight won, mean of parties "
        "| Weakest party | Detours a game | Turns |\n|---|---|---|---|---|---|---|",
    )
    for tale in story.stories().values():
        jobs = [
            (tale.key, level, learned, director, runs)
            for level, learned in PLANS
            for director in DIRECTORS
        ]
        reached: set[str] = set()
        for line, endings in pool.map(_menu_row, jobs):
            print(line)
            reached |= endings
        # Every play above got here by ending: play() only returns at an ending.
        print(f"<!-- {tale.key}: {len(reached)} of {len(tale.endings)} endings -->")


def main() -> None:
    args = [a for a in sys.argv[1:] if a != "--menus"]
    runs = int(args[0]) if args else 200
    with ProcessPoolExecutor(4) as pool:
        if "--menus" in sys.argv:
            menus(pool, runs)
            return
        for tale in story.stories().values():
            print(f"\n{tale.title}: how often it went well")
            jobs = [
                (tale.key, level, party, learned, runs)
                for level, learned in PLANS
                for party in PARTIES
            ]
            for line in pool.map(_row, jobs):
                print(line)


if __name__ == "__main__":
    main()

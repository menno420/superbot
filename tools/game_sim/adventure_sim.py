"""How often a party wins, per story, level, party and what it learned.

    python tools/game_sim/adventure_sim.py [runs]

Added 2026-12-24 with the adventure engine, to choose its numbers. It plays the
real rules, so it cannot drift from the game. Delete it if it proves unreliable.
"""

from __future__ import annotations

import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2] / "disbot"))

from services.adventure import story  # noqa: E402
from services.adventure.levels import LEVELS  # noqa: E402
from services.adventure.simulation import play  # noqa: E402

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

"""How often a party wins, per level, party and way of playing.

    python tools/game_sim/adventure_sim.py [runs]

Added 2026-12-24 with the adventure engine, to choose its numbers. It plays the
real rules, so it cannot drift from the game. Delete it if it proves unreliable.
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2] / "disbot"))

from services.adventure import rules, state, story  # noqa: E402

LEVELS = {1: "Easy", 2: "Normal", 3: "Hard"}


def _fight_move(style: str, adventure: state.Adventure, hero: state.Hero) -> str:
    foe = adventure.foe
    assert foe is not None  # noqa: S101
    if style in (rules.ATTACK, rules.DEFEND):
        return style
    if style == "random":
        moves = [rules.ATTACK, rules.DEFEND, rules.TRICK] + (
            [] if hero.rest else [rules.SPECIAL]
        )
        return random.choice(moves)  # noqa: S311
    special = hero.hero_class.special
    if foe.winding_up:
        if special in ("guard", "trip") and not hero.rest:
            return rules.SPECIAL
        return rules.DEFEND
    if foe.guarding:
        return rules.TRICK
    hurt = any(h.health < h.hero_class.health - 9 for h in adventure.party)
    if not hero.rest and (special == "fireball" or (special == "mend" and hurt)):
        return rules.SPECIAL
    return rules.ATTACK


def play(tale: story.Story, level: int, party: list[str], style: str, seed: int):
    dice = random.Random(seed)  # noqa: S311
    adventure = rules.begin(tale, level, list(enumerate(party, 1)))
    rounds, fights = 0, {}
    while adventure.ending is None:
        enemy = adventure.foe.key if adventure.foe else None
        if enemy:
            rounds += 1
            for hero in adventure.to_move:
                move = _fight_move(style, adventure, hero)
                rules.choose(tale, adventure, hero.user_id, move)
        else:
            open_ = rules.options(tale, adventure)
            pick = dice.choice(open_).key
            for hero in adventure.to_move:
                rules.choose(tale, adventure, hero.user_id, pick)
        rules.resolve(tale, adventure, dice)
        for event in adventure.events:
            if event["kind"] in ("beaten", "defeated"):
                fights[event["enemy"]] = event["kind"] == "beaten"
    return adventure, rounds, fights


def main() -> None:
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 400
    parties = (
        ["warrior"],
        ["scout"],
        ["mage"],
        ["healer"],
        ["warrior", "mage"],
        ["scout", "healer"],
        ["warrior", "scout", "mage"],
        ["warrior", "scout", "mage", "healer"],
        ["mage"] * 4,
    )
    for tale in story.stories().values():
        print(f"\n{tale.title}: % of last fights won (rounds of fighting)")
        head = "".join(f"{n + ' ' + s:>17}" for n in LEVELS.values() for s in STYLES)
        print(f"{'':34}{head}")
        for party in parties:
            cells = ""
            for level in LEVELS:
                for style in STYLES:
                    won = seen = rounds = 0
                    for seed in range(runs):
                        _, took, fights = play(tale, level, party, style, seed)
                        rounds += took
                        seen += 1
                        won += list(fights.values())[-1]
                    cells += f"{100 * won // seen:>11}% ({rounds / seen:.0f})"
            print(f"{'+'.join(party):34}{cells}")


STYLES = ("smart", "attack", "random")

if __name__ == "__main__":
    main()

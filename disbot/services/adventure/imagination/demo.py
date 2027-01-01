"""The walkthrough with a scripted provider: no model, no Discord, no database.

    PYTHONPATH=disbot python -m services.adventure.imagination.demo          # print
    PYTHONPATH=disbot python -m services.adventure.imagination.demo --play   # play the story

The answers come from ``tests/fixtures/adventure_imagination/``. They show what the
package does with an answer, not what a real model would say.
"""

# ruff: noqa: T201 — a walkthrough for a person at a terminal
from __future__ import annotations

import asyncio
import json
import random
import sys
from pathlib import Path
from typing import Any

from services.adventure import rules
from services.adventure.imagination import UnavailableError, propose
from services.adventure.imagination.fake import Fake
from services.adventure.story import Story, parse

FIXTURES = Path(__file__).parents[4] / "tests" / "fixtures" / "adventure_imagination"


def load(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _phone(reply: dict[str, Any]) -> str:
    extra = reply["data"].get("reasons", [])
    return "\n".join([reply["message"], *(f"  • {r}" for r in extra)])


async def walkthrough() -> None:
    for case in load("cases.json"):
        reply = await propose(case["request"], generate=Fake(case["model"]))
        said = case["request"]["text"] or "(no words)"
        print(f"\n== {case['name']} [{reply['status']}]\n> {said}\n{_phone(reply)}")

    request = load("cases.json")[0]["request"]
    print("\n== when the AI is not there")
    for why in (
        UnavailableError("off"),
        UnavailableError("quota"),
        TimeoutError(),
        OSError(),
    ):
        reply = await propose(request, generate=Fake(why))
        print(f"{type(why).__name__}: {reply['message']}")


async def imagined_story() -> Story:
    request = {
        "v": 1,
        "kind": "story",
        "revision": 0,
        "text": "a dragon that runs a toll bridge",
        "draft": {},
        "scene": {},
        "allowed": {},
        "history": [],
    }
    reply = await propose(request, generate=Fake(load("story_form.json")))
    return parse("imagined", reply["data"]["story"])


def play(tale: Story) -> None:
    """One hero, the real rules and dice; type a number."""
    dice = random.Random()  # noqa: S311
    state = rules.begin(tale, 2, [(1, "wanderer")])
    shown = None
    while state.ending is None:
        scene = tale.scenes[state.scene]
        if state.scene != shown:
            print(f"\n## {scene.title}\n{scene.text}")
            shown = state.scene
        if state.foe:
            foe = state.foe
            if foe.winding_up:
                print(f"! {tale.enemies[foe.key].wind_up}")
            print(f"You {state.heroes[0].health} health · enemy {foe.health}")
            keys = [("attack", "Attack"), ("defend", "Defend"), ("trick", "Trick")]
        else:
            keys = [(o.key, o.label) for o in rules.options(tale, state)]
        for number, (_, name) in enumerate(keys, 1):
            print(f"  {number}. {name}")
        answer = input("> ").strip()
        if not answer.isdigit() or not 0 < int(answer) <= len(keys):
            continue
        rules.choose(tale, state, 1, keys[int(answer) - 1][0])
        before = (state.heroes[0].health, state.foe.health if state.foe else None)
        rules.resolve(tale, state, dice)
        if state.foe and before[1] is not None:
            print(
                f"Enemy {before[1]} → {state.foe.health}, "
                f"you {before[0]} → {state.heroes[0].health}",
            )
        for event in state.events:
            if event["kind"] == "text":
                print(event["text"])
            elif event["kind"] == "roll":
                print("It works." if event["won"] else "It fails.")
    end = tale.scenes[state.scene]
    print(f"\n## {end.title}\n{end.text}")


def main() -> None:
    if "--play" in sys.argv:
        play(asyncio.run(imagined_story()))
        return
    asyncio.run(walkthrough())
    tale = asyncio.run(imagined_story())
    print(f"\n== story built and checked: {tale.title}, {len(tale.scenes)} scenes")
    print("Play it: add --play")


if __name__ == "__main__":
    main()

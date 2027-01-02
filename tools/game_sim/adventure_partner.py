"""Contract smoke test for an inspected checkout containing both PRs. No keys."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from importlib import import_module
from pathlib import Path

if __name__ == "__main__":
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    os.environ["DISCORD_BOT_TOKEN_PRODUCTION"] = "offline"
    sys.path[:0] = [
        str(Path(__file__).parents[2]),
        str(Path(__file__).parents[2] / "disbot"),
    ]

from tools.game_sim.workshop import FARMER, GHOST, GUILD, LINES, fake, pin

from services.adventure.encounter import Encounter
from services.adventure.proposal import Packet, Propose, ask
from services.adventure.workshop import Build


async def check(propose: Propose, ghost: Build | None = None) -> Encounter:
    seats = (
        await pin(1, FARMER, ()),
        ghost or await pin(2, GHOST, ("phase", "telekinesis")),
    )
    game = Encounter(GUILD, seats)

    async def unavailable(_: Packet) -> Packet:
        raise TimeoutError

    req = game.request(GUILD, 1, LINES[0])
    failure = await ask(req, generate=unavailable, propose=propose)
    if failure["status"] != "unavailable" or failure["data"]:
        raise ValueError("Provider failure did not yield an empty fallback.")

    for line in LINES:
        req = game.request(GUILD, game.actor, line)
        expected = await fake(req)
        calls: list[Packet] = []

        async def generate(prompt: Packet, *, calls=calls, expected=expected) -> Packet:
            # Exercise the provider schema, not just the adapter envelope.
            calls.append(prompt)
            schema = prompt["schema"]
            fields = schema.get("schema", schema)["properties"]
            values = {
                **expected,
                **expected["data"],
                "outcome": "propose",
                "say": "Try it.",
                "question": "",
            }
            return {k: values[k] for k in fields}

        reply = await ask(req, generate=generate, propose=propose)
        if len(calls) != 1 or reply["status"] != "propose":
            raise ValueError(
                f"Check provider schema and IDs for action {game.state.turn}."
            )
        preview = game.suggest(GUILD, game.actor, req, reply)
        print(game.confirm(GUILD, game.actor, preview))
    if game.state.ending != "free" or game.steam != 2:
        raise ValueError("Expected the three-action escape.")
    return game


async def combined(propose: Propose) -> None:
    from services.adventure.simulation import play
    from services.adventure.story import parse
    from services.adventure.workshop import Workshop

    Fake = import_module("services.adventure.imagination.fake").Fake

    fixtures = Path(__file__).parents[2] / "tests/fixtures/adventure_imagination"
    models = {
        case["name"]: case["model"]
        for case in json.loads((fixtures / "cases.json").read_text(encoding="utf-8"))
    }
    ws = Workshop(GUILD, 2)
    scope = (GUILD, 2, 1)
    ws.edit(*scope, GHOST, seen=0, powers=("phase", "telekinesis"))
    req = ws.request(*scope, "interview", "I have no body. What can I still hold?")
    question = await ask(
        req, generate=Fake(models["ghost claims immunity"]), propose=propose
    )
    if question["status"] != "clarify" or ws.interview(*scope, req, question) != GHOST:
        raise ValueError("Expected a question without a character edit.")
    req = ws.request(*scope, "interview", "I can focus the sound of the bell.")
    model = dict(
        reply="An anchor.",
        question="What interrupts you?",
        ready=False,
        changes=[
            dict(
                field="reasoning",
                value="Focus on the bell lifts one chain. Noise breaks my hold.",
            )
        ],
    )
    reply = await ask(req, generate=Fake(model), propose=propose)
    suggestion = ws.interview(*scope, req, reply)
    ws.edit(*scope, suggestion, seen=1, powers=("phase", "telekinesis"))
    req = ws.request(*scope, "review", "Review this ghost.")
    answer = await ask(
        req, generate=Fake(models["ghost makes a convincing rebuttal"]), propose=propose
    )
    ws.review(*scope, req, answer)
    ghost = ws.confirm(*scope, seen=2)
    game = await check(propose, ghost)
    last = game.journal(GUILD, 1)[-1]
    event = dict(id="exit", text=last["events"][-1]["text"])
    request = dict(
        v=1,
        kind="narrate",
        revision=game.revision,
        text="",
        draft={},
        scene=dict(events=[event]),
        allowed={},
        history=[],
    )
    reply = await ask(
        request,
        generate=Fake(dict(text="Everyone escapes.", used=["exit"])),
        propose=propose,
    )
    if reply["status"] != "propose" or reply["data"]["text"] not in event["text"]:
        raise ValueError("Expected a grounded summary.")
    refused = await ask(
        request,
        generate=Fake(dict(text="You earn 50 gold.", used=["exit"])),
        propose=propose,
    )
    if refused["status"] == "propose":
        raise ValueError("Invented reward in summary.")
    form = json.loads((fixtures / "story_form.json").read_text(encoding="utf-8"))
    story_request = dict(
        v=1,
        kind="story",
        revision=0,
        text="a dragon that runs a toll bridge",
        draft={},
        scene={},
        allowed={},
        history=[],
    )
    reply = await ask(story_request, generate=Fake(form), propose=propose)
    if reply["status"] != "propose":
        raise ValueError("Partner story failed validation.")
    story = parse("imagined", reply["data"]["story"])
    result = play(story, 2, ["wanderer", "mage"], "new", 0)
    print("Validated story reached ending", result.ending)


if __name__ == "__main__":
    try:
        partner = import_module("services.adventure.imagination")
    except ModuleNotFoundError as exc:
        if exc.name != "services.adventure.imagination":
            raise
        raise SystemExit(
            "Missing imagination package. Use an inspected combined checkout. Scripted fallback: python tools/game_sim/workshop.py --demo"
        ) from exc
    asyncio.run(combined(partner.propose))
    print("Partner action adapter passed using fake generation.")

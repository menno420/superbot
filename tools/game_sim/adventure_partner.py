"""Contract smoke test for an inspected checkout containing both PRs. No keys."""

from __future__ import annotations

import asyncio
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


async def check(propose: Propose) -> None:
    seats = (await pin(1, FARMER, ()), await pin(2, GHOST, ("phase", "telekinesis")))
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
        calls = []

        async def generate(prompt: Packet, *, calls=calls, expected=expected) -> Packet:
            # Exercise the provider schema, not just the adapter envelope.
            calls.append(prompt)
            schema = prompt["schema"]
            fields = schema.get("schema", schema)["properties"]
            values = {**expected, **expected["data"]}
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


if __name__ == "__main__":
    try:
        partner = import_module("services.adventure.imagination")
    except ModuleNotFoundError as exc:
        if exc.name != "services.adventure.imagination":
            raise
        raise SystemExit(
            "Missing imagination package. Use an inspected combined checkout. Scripted fallback: python tools/game_sim/workshop.py --demo"
        ) from exc
    asyncio.run(check(partner.propose))
    print("Partner action adapter passed using fake generation.")

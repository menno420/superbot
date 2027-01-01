"""No-key Adventure rehearsal. Run from repository root with --demo or interactively."""

from __future__ import annotations

import argparse
import asyncio
import os
import re
import sys
from dataclasses import replace
from pathlib import Path

if __name__ == "__main__":
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    os.environ["DISCORD_BOT_TOKEN_PRODUCTION"] = "offline"
    sys.path.insert(0, str(Path(__file__).parents[2] / "disbot"))
    sys.path.insert(0, str(Path(__file__).parents[2]))

from tools.game_sim.adventure_prologue import enter, opening

from services.adventure.concept import Concept
from services.adventure.encounter import Encounter
from services.adventure.heroes import SKILLS
from services.adventure.proposal import Generate, Packet, ask
from services.adventure.workshop import POWERS, Build, Workshop

LINES = (
    "I shout about an unpaid ticket!",
    "I chain the drive wheel to the emergency brake.",
    "We flee together through the exit.",
)
FARMER = Concept(
    "Ro",
    "wanderer",
    "I farm turnips and know a fare dodger.",
    dict.fromkeys(SKILLS, 25),
)
GHOST = Concept(
    "Wisp",
    "mage",
    "A bell binds my spirit to iron.",
    dict(might=100, agility=0, wits=0, heart=0),
)
GUILD = 10


async def scripted(request: Packet, *, generate: Generate) -> Packet:
    return await generate(request)


async def fake(request: Packet) -> Packet:
    """Keyword fixture, never a judgment of story quality or player reasoning."""
    kind = request["kind"]
    reply: Packet = dict(
        v=1,
        kind=kind,
        revision=request["revision"],
        status="propose",
        message="Scripted suggestion",
        data={},
    )
    if kind == "interview":
        reply.update(
            message="What gave you that power? What happens when its source is gone?",
            data=dict(changes={}),
        )
    elif kind == "review":
        reply.update(
            message="Only listed mechanics will work.",
            data=dict(
                verdict="accept",
                reasons=["Scripted rehearsal of the selected mechanics."],
                effects=[
                    dict(op=op, target="self", source="innate")
                    for op in request["allowed"]["effects"]
                ],
            ),
        )
    else:
        words = set(re.findall("[a-z]+", request["text"].lower()))
        actions = [
            op
            for op, keys in (
                ("distract", {"shout", "fare", "ticket", "distract"}),
                ("immobilize", {"chain", "bind", "immobilize"}),
                ("escape", {"run", "escape", "flee", "exit"}),
                ("vent", {"vent", "drain", "valve"}),
            )
            if words & keys
        ]
        if len(actions) != 1 or words & {"not", "never", "don", "without"}:
            reply.update(
                status="clarify", message="Try one plan with shout, chain or flee."
            )
        else:
            op = actions[0]
            target, source = {
                "distract": ("engine", request["scene"]["actor"]),
                "immobilize": ("engine", "chain"),
                "escape": ("party", "exit"),
                "vent": ("engine", "valve"),
            }[op]
            reply["data"] = dict(
                intent=op, effects=[dict(op=op, target=target, source=source)]
            )
    return reply


async def pin(
    owner: int, concept: Concept, powers: tuple[str, ...], *, interactive: bool = False
) -> Build:
    scope = (GUILD, owner, 1)
    ws = Workshop(GUILD, owner)
    rev = ws.edit(*scope, concept, seen=0, powers=powers)
    while True:
        request = ws.request(*scope, "interview", concept.reasoning)
        reply = await ask(request, generate=fake, propose=scripted)
        ws.interview(*scope, request, reply)
        if interactive:
            print(reply["message"])
            answer = input("Edit your explanation, or Enter to keep it > ").strip()
            if answer:
                concept = replace(concept, reasoning=answer)
                rev = ws.edit(*scope, concept, seen=rev.number, powers=powers)
                continue
        request = ws.request(*scope, "review", "Review this character.")
        reply = await ask(request, generate=fake, propose=scripted)
        active = ws.review(*scope, request, reply)
        if interactive:
            print(
                f"{concept.name} · {concept.reasoning}\n{dict(concept.allocation)} · active {active or 'none'} · everything else is story only."
            )
            if input("Pin this build? [y/N] ").strip().lower() != "y":
                raise SystemExit("No build confirmed.")
        ws.confirm(*scope, seen=rev.number)
        return Workshop.from_json(GUILD, owner, ws.to_json(GUILD, owner)).pinned(
            *scope, rev.number
        )


def edit() -> tuple[Concept, tuple[str, ...]]:
    print("P1 is Ro, a farmer. P2 defaults to Wisp, a ghost. Enter keeps each default.")
    print(
        "phase prevents grasping. telekinesis lifts the chain once (+2).\noverload adds +2 twice, then costs 3 HP per roll. Other wishes are fiction."
    )
    name = input("Name [Wisp] > ").strip() or GHOST.name
    reason = (
        input("Your nature and why [bell-bound ghost] > ").strip() or GHOST.reasoning
    )
    stats = input("Might Agility Wits Heart [100 0 0 0] > ").split() or [
        "100",
        "0",
        "0",
        "0",
    ]
    powers = (
        input(f"Choose from {POWERS} [phase telekinesis] or none > ").strip()
        or "phase telekinesis"
    )
    return Concept(
        name, "mage", reason, dict(zip(SKILLS, map(int, stats), strict=True))
    ), (() if powers == "none" else tuple(powers.split()))


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument(
        "--story",
        action="store_true",
        help="Scripted prologue through the story adapter",
    )
    parser.add_argument("--no-chain", action="store_true")
    parser.add_argument("--dry", action="store_true", help="Empty boiler")
    parser.add_argument(
        "--unavailable", action="store_true", help="Simulate action provider failure"
    )
    args = parser.parse_args()
    if args.story and (args.no_chain or args.dry):
        parser.error(
            "Choose either --story or the --no-chain / --dry scenario overrides."
        )
    print("OFFLINE · scripted responses · synthetic party · no provider")
    while True:
        try:
            concept, powers = (GHOST, ("phase", "telekinesis")) if args.demo else edit()
            seats = (
                await pin(1, FARMER, ()),
                await pin(2, concept, powers, interactive=not args.demo),
            )
            break
        except ValueError as exc:
            if args.demo:
                raise
            print(exc)
    dry = args.dry
    if args.story:
        tale = await opening(scripted)
        print(tale.scenes[tale.start].text)
        route = (
            "locker"
            if args.demo
            else input("Confirm 1 take a chain / 2 vent steam / q quit > ").strip()
        )
        if not args.demo and route not in ("1", "2"):
            return
        dry = (
            enter(tale, seats, "valve" if route == "2" else "locker") == "vented" or dry
        )
    game = Encounter(
        GUILD,
        seats,
        chain=not (args.no_chain or (args.story and dry)),
        steam=0 if dry else 2,
    )
    print(
        "Escape the Ticket Engine before the doors close.",
        "One chain can lock its wheel for one action."
        if game.chain
        else "No chain available.",
        f"Steam {game.steam}.",
    )
    if game.steam:
        print("A pressure valve hisses. You can also write a plan to vent it.")
    print("Try:", *(LINES if game.chain else (LINES[0], LINES[-1])), sep="\n")

    async def unavailable(_: Packet) -> Packet:
        raise TimeoutError

    while not game.state.ending:
        actor = game.actor
        if args.demo:
            line = LINES[min(game.revision, 2)] if game.chain else LINES[-1]
            print(f"P{actor} > {line}")
        else:
            chain = "2 chain / " if "immobilize" in game.options(GUILD, actor) else ""
            line = input(
                f"Turn {game.state.turn}/8 · P{actor} · 1 shout / {chain}3 flee / h history / q quit / write > "
            ).strip()
        if line == "q":
            return
        if line == "h":
            for row in game.journal(GUILD, actor):
                print(
                    f"Turn {row['turn']} · P{next(iter(row['choices']))} · {row['events'][-1]['text']}"
                )
            continue
        try:
            if line in ("1", "2", "3"):
                preview = game.quick(
                    GUILD, actor, ("distract", "immobilize", "escape")[int(line) - 1]
                )
            else:
                req = game.request(GUILD, actor, line)
                reply = await ask(
                    req,
                    generate=unavailable if args.unavailable else fake,
                    propose=scripted,
                )
                if reply["status"] != "propose":
                    print(reply["message"])
                    if not args.demo:
                        continue
                    print("Demo fallback · quick choice 3 (flee)")
                    preview = game.quick(GUILD, actor, "escape")
                else:
                    preview = game.suggest(GUILD, actor, req, reply)
            print(preview.summary)
            if args.demo or input("Confirm? [y/N] ").strip().lower() == "y":
                print(game.confirm(GUILD, actor, preview))
                game = Encounter.restore(GUILD, seats, game.save())
        except ValueError as exc:
            if args.demo:
                raise
            print(exc)


if __name__ == "__main__":
    asyncio.run(main())

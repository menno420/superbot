"""One optional, scripted story proposal with a bounded link to the workshop.

Only the host's confirmed route selects scenario resources. A generated
opening can supply flavor but cannot define costs, exits or extra turns.
"""

from __future__ import annotations

import random
from copy import deepcopy

from services.adventure import rules
from services.adventure.proposal import Packet, Propose, ask
from services.adventure.story import Story, parse
from services.adventure.workshop import Build

_OPENING = {
    "title": "The last carriage",
    "teaser": "A brake bell rings twice.",
    "minutes": "1",
    "emoji": "🚂",
    "start": "bell",
    "scenes": {
        "bell": {
            "title": "Before the whistle",
            "text": "The van is filling with white vapor. Through a broken slat you see the inspector checking fares. You have time for one detour.",
            "options": [
                dict(
                    key="locker",
                    label="Take a brake chain",
                    emoji="🔗",
                    win=dict(text="A single chain hangs behind a coat.", goto="wheel"),
                ),
                dict(
                    key="valve",
                    label="Vent the boiler",
                    emoji="💨",
                    win=dict(text="The hiss fades to a whisper.", goto="dry"),
                ),
            ],
        },
        "wheel": dict(
            title="Locker",
            text="You reach the wheel.",
            ending=dict(key="chain", title="Chain in hand", emoji="🔗"),
        ),
        "dry": dict(
            title="Valve",
            text="The wheels stop.",
            ending=dict(key="vented", title="No steam", emoji="💨"),
        ),
    },
}


async def opening(propose: Propose) -> Story:
    async def written(_: Packet) -> Packet:
        return dict(
            v=1,
            kind="story",
            revision=0,
            status="propose",
            message="Try this opening.",
            data=dict(story=deepcopy(_OPENING)),
        )

    req = dict(
        v=1,
        kind="story",
        revision=0,
        text="An inspector on a night train",
        draft={},
        scene={},
        allowed={},
        history=[],
    )
    reply = await ask(req, generate=written, propose=propose)
    if reply["status"] != "propose":
        raise ValueError("No opening available.")
    raw = reply["data"]["story"]
    # Preserve only text for the agreed scenes. Never install proposed rules.
    safe = deepcopy(_OPENING)
    for key, scene in safe["scenes"].items():
        text = raw["scenes"][key]["text"]
        if not isinstance(text, str) or not text.strip() or not text.isprintable():
            raise ValueError("Invalid story text.")
        scene["text"] = text
    return parse("bell", safe)


def enter(story: Story, seats: tuple[Build, Build], choice: str) -> str:
    state = rules.begin(
        story, 2, [(b.owner_id, b.revision.concept.hero) for b in seats]
    )
    rules.choose(story, state, seats[0].owner_id, choice)
    rules.resolve(story, state, random.Random(0))  # noqa: S311
    if state.ending not in ("chain", "vented"):
        raise ValueError("The opening did not resolve.")
    return state.ending

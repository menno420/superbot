"""A turn told from what the game already resolved, and from nothing else."""

from __future__ import annotations

import re
from typing import Any

from services.adventure import modes
from services.adventure.imagination import decode, prompts
from services.adventure.imagination.contract import (
    MAX_MESSAGE,
    PROPOSE,
    UNAVAILABLE,
    RefusalError,
    Request,
    scrub,
    view,
)
from services.ai_gateway import StoryMode

MAX_TOLD = 500

#: Things a teller likes to invent. A word of a group may only be told when the
#: resolved events have a word of that group. A cheap net, not a proof.
_CLAIMS = {
    "harm": r"wound|bleed|blood|damage|hurt|injur|dies|died|dead|death|kill|slain"
    r"|gewond|bloed|schade|sterf|stierf|dood|gedood",
    "reward": r"reward|treasure|gold|coin|loot|prize|beloning|schat|goud|munt|buit",
    "gain": r"receiv|finds|found|obtain|pockets|krijgt|vindt|vond|ontvang",
    "ally": r"joins|joined|ally|allies|befriend|surrender|bondgeno|vriend|geeft zich",
    "vote": r"vote|votes|voted|agrees|agreed|stemt|stemmen|akkoord",
}

_TASK = """\
Tell what just happened, from events only. Nothing else happened: no damage, vote, \
ally, object, reward or feeling that no event names. Say what failed as failed. Make \
it clear who helped whom, what changed, and what the enemy visibly prepares, when an \
event says so. Two to four short sentences, no numbers, no questions.

events: list in used the ids of the events you told. {tone}"""


def _mode(request: Request) -> StoryMode:
    try:
        return StoryMode(request.allowed.get("story_mode", StoryMode.STANDARD))
    except ValueError:
        return StoryMode.STANDARD


def written(request: Request) -> str:
    """The resolved lines themselves: always true, so always a fair fallback."""
    lines = (e["text"] for e in view(request.scene).get("events", []))
    return " ".join(" ".join(lines).split())[:MAX_MESSAGE]


def prompt(request: Request) -> dict[str, Any]:
    seen = view(request.scene)
    if not seen.get("events"):
        raise RefusalError("nothing_to_tell", "Nothing has happened yet.")
    # No draft and no history: a recap is read by everybody.
    public = {
        "place": seen.get("title", ""),
        "scene": seen.get("text", ""),
        "events": seen["events"],
    }
    return prompts.build(
        "narrate",
        _TASK.format(tone=modes.TONE[_mode(request)]),
        scrub(public),
        {"text": prompts.STRING, "used": prompts.strings()},
        tokens=300,
        seconds=12.0,
    )


def _invented(told: str, seen: dict[str, Any]) -> bool:
    happened = " ".join(e["text"] for e in seen["events"]).casefold()
    known = " ".join((happened, seen.get("title", ""), seen.get("text", ""))).casefold()
    told = told.casefold()
    for pattern in _CLAIMS.values():
        claim = rf"\b(?:{pattern})"
        if re.search(claim, told) and not re.search(claim, happened):
            return True
    names = (r["label"] for r in (*seen["entities"], *seen["objects"]))
    return any(n.casefold() in told and n.casefold() not in known for n in names)


async def read(request: Request, raw: Any) -> tuple[str, str, dict[str, Any], str]:
    answer = decode.fields(raw, "text", "used")
    told = decode.text(answer["text"], MAX_TOLD)
    seen = view(request.scene)
    ids = {e["id"] for e in seen["events"]}
    used = decode.listing(answer["used"], 40)
    if not used or not all(isinstance(u, str) and u in ids for u in used):
        raise decode.bad()
    if any(c.isdigit() for c in told) or _invented(told, seen):
        raise RefusalError("ungrounded", written(request), UNAVAILABLE)
    return PROPOSE, told, {"text": told}, ""

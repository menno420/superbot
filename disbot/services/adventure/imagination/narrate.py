"""A turn told from what the game already resolved, and from nothing else."""

from __future__ import annotations

import re
from typing import Any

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

MAX_TOLD = 500

#: Things a teller likes to invent. A word of a group may only be told when the
#: resolved events have a word of that group. Whole words, English and Dutch.
#: A cheap net, not a proof: keep the event lines visible under a told text.
_CLAIMS = {
    "harm": r"wounds?|wounded|bleeds?|bleeding|bloody?|damaged?|hurts?|injur\w*|dies|died"
    r"|dead|death|kill\w*|slain|broken|unconscious|gewond\w*|verwond\w*|bloed\w*|schade"
    r"|beschadig\w*|sterft|stierf|gestorven|dood|gedood",
    "reward": r"rewards?|treasure|gold|coins?|loot|prize|beloning|schat|goud|munt(?:en)?"
    r"|buit",
    "gain": r"receives?|received|finds|found|obtains?|pockets|krijgt|kreeg|vindt|vond"
    r"|ontvangt",
    "ally": r"joins|joined|ally|allies|befriend\w*|surrenders?|surrendered|bondgeno\w+"
    r"|vriend\w*|geeft zich",
    "vote": r"votes?|voted|agrees?|agreed|stemt|gestemd|akkoord",
    "held": r"holds? fast|stuck|stops?|stopped|trapped|chains the|jams?|jammed|vast"
    r"|stopt|klem",
    "gone": r"flees?|fled|escapes?|escaped|runs? away|vlucht\w*|ontsnap\w*",
    "beaten": r"defeats?|defeated|beaten|wins?|won|collapses?|collapsed|falls?|fell"
    r"|verslagen|verslaat|wint|gewonnen",
}

_TASK = """\
Tell what just happened, from events only. Nothing else happened: no damage, vote, \
ally, object, reward or feeling that no event names. If an event says something \
missed or failed, use that same word. Never say anything is held, stopped, broken, \
fled or defeated unless an event says so. Make it clear who helped whom, what \
changed, and what the enemy visibly prepares, when an event says so. Two to four \
short sentences, no numbers, no questions.

events: list in used the ids of the events you told."""


def written(request: Request) -> str:
    """The resolved lines themselves: always true, so always a fair fallback."""
    lines = (e["text"] for e in view(request.scene).get("events", []))
    # An event can quote a player, so it is cleaned like everything else.
    return " ".join(decode.strip(scrub(" ".join(lines))).split())[:MAX_MESSAGE]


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
        request,
        _TASK,
        scrub(public),
        {"text": prompts.STRING, "used": prompts.strings()},
        tokens=300,
        seconds=12.0,
    )


def _has(pattern: str, value: str) -> bool:
    return re.search(rf"(?<!\w)(?:{pattern})(?!\w)", value) is not None


def _invented(told: str, seen: dict[str, Any]) -> bool:
    happened = " ".join(e["text"] for e in seen["events"]).casefold()
    known = " ".join((happened, seen.get("title", ""), seen.get("text", ""))).casefold()
    told = told.casefold()
    if any(_has(p, told) and not _has(p, happened) for p in _CLAIMS.values()):
        return True
    names = (r["label"].casefold() for r in (*seen["entities"], *seen["objects"]))
    return any(_has(re.escape(n), told) and n not in known for n in names)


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

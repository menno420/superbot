"""A written plan becomes effects the game knows, or an honest "not that".

The same path serves an enemy: ``scene.actor`` names a creature of the enemy side.
Then the draft, the history and the typed words are left out, so the creature only
knows what ``scene.observed`` and the visible scene say.
"""

from __future__ import annotations

from typing import Any

from services.adventure.imagination import decode, prompts
from services.adventure.imagination.contract import (
    CLARIFY,
    PROPOSE,
    UNSUPPORTED,
    BadRequestError,
    RefusalError,
    Request,
    scrub,
    view,
)
from services.adventure.imagination.effects import actor, checked, label, ops, side

OUTCOMES = ("propose", "clarify", "impossible", "unmodelled")
_QUOTE = 300

_TASK = """\
A player wrote what their character tries. Turn it into effects the game can run.

Use only what is there: entities, objects, their conditions and resources, the actor's \
abilities, and what allies already set up in pending. Things are named by id. \
Something that is not listed does not exist. Only the ops in allowed_ops exist; \
source is what does it (the actor, an ability, an object, or "innate" for a body's own \
power), target is what it is done to, and "party" is the whole group for an escape.

outcome propose: the plan is clear and possible. Keep the player's method: never swap \
it for an attack or an easier plan, and never drop half of it. clarify: two readings \
fit; put one short question. impossible: it can't work here; say why. unmodelled: it \
could work in the story but no op does it, such as a deal the game can't make; say \
what the player is proposing.

say: the risk, the things that matter and what an ally could add. Never say whether it \
succeeds, never give numbers, never tell what others do in answer."""

_ENEMY_TASK = """\
You play one creature of the enemy side: scene.actor. Decide what it does now. It \
knows only this view and what is in observed: nothing about the players' character \
sheets, plans or secrets. Stay within its nature, abilities and resources. At a \
higher difficulty it chooses more wisely with the same knowledge; it never gains \
powers or knowledge. When a player's clever move leaves it no good answer, that move \
works: answer clarify with an empty question and no effects.

outcome propose: effects from allowed_ops. say: what the players can see it do or \
prepare, without its reasons and without numbers."""


def _seen(request: Request) -> dict[str, Any]:
    seen = view(request.scene)
    if seen.get("actor") and actor(seen) is None:
        raise BadRequestError("actor")
    return seen


def prompt(request: Request) -> dict[str, Any]:
    seen = _seen(request)
    enemy = side(seen) == "enemy"
    if not enemy and not request.text:
        raise RefusalError("question", "What do you want to try?", CLARIFY)
    offered = ops(request)
    payload: dict[str, Any] = {"scene": seen, "allowed_ops": offered}
    if enemy:
        payload["difficulty"] = request.allowed.get("difficulty", "normal")
    else:
        payload |= {
            "player_says": request.text,
            "character": request.draft,
            "history": request.history,
        }
    return prompts.build(
        "action",
        _ENEMY_TASK if enemy else _TASK,
        scrub(payload),
        {
            "outcome": prompts.words(list(OUTCOMES)),
            "intent": prompts.STRING,
            "effects": prompts.effects(offered),
            "say": prompts.STRING,
            "question": prompts.STRING,
        },
        tokens=400,
        seconds=12.0,
    )


def _plain_effects(seen: dict[str, Any], found: list[dict[str, str]]) -> str:
    lines = []
    for e in found:
        by = "your own power" if e["source"] == "innate" else label(seen, e["source"])
        on = {"party": "the party", "self": "yourself"}.get(e["target"])
        lines.append(f"{e['op']} {on or label(seen, e['target'])} ({by})")
    return "; ".join(lines)


async def read(request: Request, raw: Any) -> tuple[str, str, dict[str, Any], str]:
    answer = decode.fields(raw, "outcome", "intent", "effects", "say", "question")
    outcome = decode.pick(answer["outcome"], OUTCOMES)
    intent = decode.text(answer["intent"], 200, empty=True)
    say = decode.text(answer["say"], 400, empty=True)
    if any(c.isdigit() for c in say):
        say = ""  # numbers are the game's
    question = decode.text(answer["question"], 200, empty=True)
    seen = _seen(request)
    enemy = side(seen) == "enemy"
    if outcome == "propose":
        found = checked(request, seen, answer["effects"])
        if not found or not intent:
            raise decode.bad()
        if enemy:
            who = label(seen, seen["actor"])
            message = say or f"The {who} gets ready to act."
        else:
            plan = _plain_effects(seen, found)
            message = f"{say} Confirm to try: {plan}.".strip()
        return PROPOSE, message, {"effects": found, "intent": intent}, ""
    if enemy:
        raise RefusalError("impossible", say or "It hesitates.", UNSUPPORTED)
    if outcome == "clarify":
        if not question:
            raise decode.bad()
        return CLARIFY, question, {}, "question"
    yours = " ".join(request.text.split())[:_QUOTE]
    if outcome == "impossible":
        why = say or "Something you need for it is missing."
        return UNSUPPORTED, f"That can't work here. {why}", {}, "impossible"
    message = (
        f"The game can't run this yet, and nothing has happened. Your plan, as you "
        f"wrote it: “{decode.strip(yours)}”. {say}"
    )
    return UNSUPPORTED, message.strip(), {}, "unmodelled"

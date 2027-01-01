"""A written plan becomes effects the game knows, or an honest "not that".

The same path serves an enemy: ``scene.actor`` names a creature of the enemy side.
Then the draft, the history, the typed words and what the players have set up are
left out, and of each player only the name and what anybody can see is passed on.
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
from services.adventure.imagination.effects import (
    actor,
    checked,
    label,
    most,
    ops,
    side,
)

OUTCOMES = ("propose", "clarify", "impossible", "unmodelled")
_QUOTE = 300
_PUBLIC = ("id", "label", "side", "conditions")

_TASK = """\
A player wrote what their character tries. Turn it into effects the game can run.

Use only what is there: entities, objects, their conditions and resources, the actor's \
abilities, and what allies already set up in pending. Something that is not listed \
does not exist. Only the ops in allowed_ops exist.

The ops: distract keeps a creature's attention (the target is a creature). immobilize \
holds or blocks a target. escape gets yourself or the party away. phase passes through \
matter. telekinesis moves something without touching it.

source is what does it, by id: the actor for anything done with body, voice or wits \
(shouting, grabbing, running); one of the actor's abilities; or an object they use. \
Use "innate" only for an op listed in the actor's innate. target is an entity or \
object id, "self" for the actor, or "party" for an escape.

At most max_effects effects. A plan with more moves than that is clarify: ask which \
comes first.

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

outcome propose: effects from allowed_ops, by id as for a player. say: what the \
players can see it do or prepare, without its reasons and without numbers."""


def _seen(request: Request) -> dict[str, Any]:
    seen = view(request.scene)
    who = actor(seen)
    if "actor" in seen and (
        who is None or who.get("side") not in ("party", "enemy", "neutral")
    ):
        raise BadRequestError("actor")
    if side(seen) != "enemy":
        return seen
    # A creature gets what anybody can see, never a sheet or a plan.
    seen["entities"] = [
        e if e.get("side") == "enemy" else {k: e[k] for k in _PUBLIC if k in e}
        for e in seen["entities"]
    ]
    seen.pop("pending", None)
    return seen


def prompt(request: Request) -> dict[str, Any]:
    seen = _seen(request)
    enemy = side(seen) == "enemy"
    if not enemy and not request.text:
        raise RefusalError("question", "What do you want to try?", CLARIFY)
    offered = ops(request)
    payload: dict[str, Any] = {
        "scene": seen,
        "allowed_ops": offered,
        "max_effects": most(request),
    }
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
        request,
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


def _sentence(seen: dict[str, Any], effect: dict[str, str]) -> str:
    """One effect as a line somebody can say yes to."""
    op, target, source = effect["op"], effect["target"], effect["source"]
    who = (actor(seen) or {}).get("id")
    own = source in (who, "innate")
    with_ = "" if own else f" with the {label(seen, source)}"
    on = (
        "yourself"
        if target in ("self", who)
        else "the party"
        if target == "party"
        else f"the {label(seen, target)}"
    )
    if op == "distract":
        return f"keep the attention of {on}{with_}"
    if op == "immobilize":
        return f"hold {on}{with_}"
    if op == "escape":
        away = "get the party out" if target == "party" else "get away"
        return away + ("" if own else f" through the {label(seen, source)}")
    return f"use {op} on {on}{with_}"


async def read(request: Request, raw: Any) -> tuple[str, str, dict[str, Any], str]:
    answer = decode.fields(raw, "outcome", "intent", "effects", "say", "question")
    outcome = decode.pick(answer["outcome"], OUTCOMES)
    intent = decode.text(answer["intent"], 200, empty=True)
    say = decode.text(answer["say"], 400, empty=True)
    question = decode.text(answer["question"], 200, empty=True)
    seen = _seen(request)
    enemy = side(seen) == "enemy"
    if outcome == "propose":
        found = checked(request, seen, answer["effects"])
        if not found or not intent:
            raise decode.bad()
        if any(c.isdigit() for c in say):
            say = ""  # numbers are the game's
        if enemy:
            message = say or f"The {label(seen, seen['actor'])} gets ready to act."
        else:
            plan = " and ".join(_sentence(seen, e) for e in found)
            message = f"{say} You try to {plan}. Confirm?".strip()
        return PROPOSE, message, {"effects": found, "intent": intent}, ""
    if any(c.isdigit() for c in say):
        say = ""
    if enemy:
        raise RefusalError("impossible", say or "It hesitates.", UNSUPPORTED)
    if outcome == "clarify":
        if not question:
            raise decode.bad()
        return CLARIFY, question, {}, "question"
    if outcome == "impossible":
        why = say or "It can't be done as written."
        return UNSUPPORTED, f"That can't work here. {why}", {}, "impossible"
    yours = " ".join(decode.strip(request.text).split())
    if len(yours) > _QUOTE:
        yours = f"{yours[:_QUOTE]}…"
    message = (
        "The game can't run this yet, and nothing has happened. "
        f"Your plan, as you wrote it: “{yours}” {say}"
    )
    return UNSUPPORTED, message.strip(), {}, "unmodelled"

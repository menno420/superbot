"""Which effects are possible for whom. The one place that reads ids from a model."""

from __future__ import annotations

import re
from typing import Any

from services.adventure.imagination import decode
from services.adventure.imagination.contract import CLARIFY, RefusalError, Request

MAX_EFFECTS = 3
#: Things done in the scene. A review of a character never proposes these.
MOVES = frozenset({"distract", "immobilize", "escape"})
_ON_CREATURES = frozenset({"distract"})
_PLAYER = re.compile(r"player_\d+\Z")


def ops(request: Request) -> list[str]:
    """What the caller offers now. Nothing else exists."""
    offered = request.allowed.get("effects", [])
    if not isinstance(offered, list):
        return []
    return list(dict.fromkeys(o for o in offered if isinstance(o, str) and o))[:20]


def most(request: Request) -> int:
    """How many effects one action may have. One, unless the caller offers more."""
    offered = request.allowed.get("max_effects", 1)
    return min(offered, MAX_EFFECTS) if type(offered) is int and offered > 0 else 1


def label(seen: dict[str, Any], key: str) -> str:
    for record in (*seen["entities"], *seen["objects"]):
        if record["id"] == key:
            return record["label"]
        for ability in record.get("abilities", []):
            if ability["id"] == key:
                return ability.get("label", key)
    return key


def actor(seen: dict[str, Any]) -> dict[str, Any] | None:
    """``scene.actor``; without it the only ``player_<n>`` in the scene."""
    if "actor" in seen:
        return next((e for e in seen["entities"] if e["id"] == seen["actor"]), None)
    players = [e for e in seen["entities"] if _PLAYER.match(e["id"])]
    return players[0] if len(players) == 1 else None


def side(seen: dict[str, Any]) -> str:
    who = actor(seen)
    return who.get("side", "party") if who else "party"


def _amount(record: dict[str, Any] | None, resource: str) -> float | None:
    found = (record or {}).get("resources", {}).get(resource)
    return found if isinstance(found, int | float) else None


def _spent(thing: dict[str, Any], owner: dict[str, Any] | None) -> str:
    """The resource it needs and nobody has; empty when it can be used."""
    resource = thing.get("uses")
    if not isinstance(resource, str) or not resource:
        return ""
    have = _amount(thing, resource)
    if have is None:
        have = _amount(owner, resource)
    return resource if not have or have <= 0 else ""


def _sources(seen: dict[str, Any]) -> tuple[dict[str, str], set[str]]:
    """Every source the actor may use, with the resource it lacks (or empty).

    The second value: the sources that are things, which can do one job at once.
    """
    who = actor(seen)
    mine = side(seen)
    if who is None:
        # Nobody knows who typed, so only a party of one has a body to use.
        party = [e for e in seen["entities"] if e.get("side") == mine]
        who = party[0] if len(party) == 1 else None
    found: dict[str, str] = {}
    things: set[str] = set()
    if who is not None:
        found[who["id"]] = ""
        for ability in who.get("abilities", []):
            found[ability["id"]] = _spent(ability, who)
    for thing in seen["objects"]:
        if thing.get("available") is False:
            continue
        if thing.get("held_by") and (who is None or thing["held_by"] != who["id"]):
            continue  # somebody else holds it; their own action uses it
        found[thing["id"]] = _spent(thing, who)
        things.add(thing["id"])
    return found, things


def _innate(seen: dict[str, Any], op: str) -> bool:
    """Whether the actor's own body can do this (``entity.innate``)."""
    listed = (actor(seen) or {}).get("innate")
    return isinstance(listed, list) and op in listed


def checked(
    request: Request,
    seen: dict[str, Any],
    raw: Any,
    *,
    review: bool = False,
) -> list[dict[str, str]]:
    """The proposed effects, or a :class:`RefusalError` that says what is wrong."""
    offered = ops(request)
    who = actor(seen)
    me = who["id"] if who else None
    sources, things = _sources(seen)
    targets = {r["id"] for r in (*seen["entities"], *seen["objects"])}
    targets |= {"self", "party"}
    if review:
        offered = [o for o in offered if o not in MOVES]
        abilities = request.draft.get("abilities", [])
        for ability in abilities if isinstance(abilities, list) else []:
            if isinstance(ability, dict) and isinstance(ability.get("id"), str):
                sources.setdefault(ability["id"], "")
        targets = {"self"}
    creatures = {e["id"] for e in seen["entities"]}
    taken = {
        p.get("source"): p.get("actor")
        for p in seen.get("pending", [])
        if p.get("actor") != me
    }
    items = decode.listing(raw, MAX_EFFECTS * 2 if review else MAX_EFFECTS)
    if not review and len(items) > most(request):
        raise RefusalError(
            "conflict",
            "That is more than one move. Which part do you do first?",
            CLARIFY,
        )
    found: list[dict[str, str]] = []
    for item in items:
        effect = decode.fields(item, "op", "target", "source")
        op, target, source = effect["op"], effect["target"], effect["source"]
        if not all(isinstance(v, str) for v in (op, target, source)):
            raise decode.bad()
        if op not in offered:
            raise RefusalError("not_allowed", "The game can't do that here yet.")
        if source == "innate":
            if not (review or _innate(seen, op)):
                raise RefusalError(
                    "bad_reference",
                    "Your character can't do that by themselves here.",
                )
        elif source not in sources:
            raise RefusalError("bad_reference", _nothing_to_use(seen, things))
        elif sources[source]:
            raise RefusalError(
                "no_resource",
                f"There is no {sources[source]} left for the {label(seen, source)}.",
            )
        if target not in targets or (op in _ON_CREATURES and target not in creatures):
            raise RefusalError("bad_reference", "That isn't a target you can reach.")
        if op == "escape" and target not in ("self", "party", me):
            raise RefusalError("bad_reference", "Escaping is something you do.")
        if source in things:
            if source in taken:
                other = label(seen, str(taken[source]))
                raise RefusalError(
                    "conflict",
                    f"{other} is already using the {label(seen, source)}. "
                    "What else could you try?",
                    CLARIFY,
                )
            if any(e["source"] == source for e in found):
                raise RefusalError(
                    "conflict",
                    f"The {label(seen, source)} can only do one thing this turn. "
                    "Pick one.",
                    CLARIFY,
                )
        if review and any(e["op"] == op for e in found):
            raise decode.bad()
        found.append({"op": op, "target": target, "source": source})
    return found


def _nothing_to_use(seen: dict[str, Any], things: set[str]) -> str:
    here = [label(seen, t["id"]) for t in seen["objects"] if t["id"] in things]
    if not here:
        return "That isn't here to use. What else could you try?"
    return f"That isn't here to use. Within reach: {', '.join(here[:6])}."

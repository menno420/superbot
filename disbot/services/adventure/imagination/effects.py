"""Which effects are possible for whom. The one place that reads ids from a model."""

from __future__ import annotations

from typing import Any

from services.adventure.imagination import decode
from services.adventure.imagination.contract import CLARIFY, RefusalError, Request

MAX_EFFECTS = 3
#: Ops that a body can do by itself, so "innate" may be their source.
INNATE_OPS = frozenset({"phase", "telekinesis"})
_ON_CREATURES = frozenset({"distract"})


def ops(request: Request) -> list[str]:
    """What the caller offers now. Nothing else exists."""
    offered = request.allowed.get("effects", [])
    if not isinstance(offered, list):
        return []
    return list(dict.fromkeys(o for o in offered if isinstance(o, str) and o))[:20]


def label(seen: dict[str, Any], key: str) -> str:
    for record in (*seen["entities"], *seen["objects"]):
        if record["id"] == key:
            return record["label"]
        for ability in record.get("abilities", []):
            if ability["id"] == key:
                return ability.get("label", key)
    return key


def actor(seen: dict[str, Any]) -> dict[str, Any] | None:
    return next((e for e in seen["entities"] if e["id"] == seen.get("actor")), None)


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


def _sources(
    seen: dict[str, Any],
) -> tuple[dict[str, str], set[str]]:
    """Every source the actor may use, with the resource it lacks (or empty).

    The second value: the sources that are things, which can do one job at once.
    """
    who = actor(seen)
    mine = side(seen)
    doers = [who] if who else [e for e in seen["entities"] if e.get("side") == mine]
    found: dict[str, str] = {}
    things: set[str] = set()
    for one in doers:
        found[one["id"]] = ""
        for ability in one.get("abilities", []):
            found[ability["id"]] = _spent(ability, one)
    allies = {e["id"] for e in seen["entities"] if e.get("side") == mine}
    for thing in seen["objects"]:
        holder = thing.get("held_by")
        if thing.get("available") is False:
            continue
        if holder and who and holder != who["id"]:
            continue  # somebody else holds it; their own action uses it
        if holder and holder not in allies:
            continue
        found[thing["id"]] = _spent(thing, who)
        things.add(thing["id"])
    return found, things


def checked(
    request: Request,
    seen: dict[str, Any],
    raw: Any,
    *,
    review: bool = False,
) -> list[dict[str, str]]:
    """The proposed effects, or a :class:`RefusalError` that says what is wrong."""
    offered = ops(request)
    sources, things = _sources(seen)
    targets = {r["id"] for r in (*seen["entities"], *seen["objects"])}
    targets |= {"self", "party"}
    if review:
        abilities = request.draft.get("abilities", [])
        if isinstance(abilities, list):
            sources.update(
                {
                    a["id"]: ""
                    for a in abilities
                    if isinstance(a, dict) and isinstance(a.get("id"), str)
                },
            )
        targets = {"self"}
    creatures = {e["id"] for e in seen["entities"]}
    taken = {
        p.get("source"): p.get("actor")
        for p in seen.get("pending", [])
        if p.get("actor") != seen.get("actor")
    }
    found: list[dict[str, str]] = []
    for item in decode.listing(raw, MAX_EFFECTS):
        effect = decode.fields(item, "op", "target", "source")
        op, target, source = effect["op"], effect["target"], effect["source"]
        if not all(isinstance(v, str) for v in (op, target, source)):
            raise decode.bad()
        if op not in offered:
            raise RefusalError("not_allowed", "The game can't do that here yet.")
        if source == "innate" and op in INNATE_OPS:
            pass
        elif source not in sources:
            raise RefusalError("bad_reference", _nothing_to_use(seen, things))
        elif sources[source]:
            raise RefusalError(
                "no_resource",
                f"There is no {sources[source]} left for the {label(seen, source)}.",
            )
        if target not in targets or (op in _ON_CREATURES and target not in creatures):
            raise RefusalError(
                "bad_reference", "That isn't a target you can reach here."
            )
        if op == "escape" and target not in ("self", "party", seen.get("actor")):
            raise RefusalError(
                "bad_reference", "Escaping is something you do yourselves."
            )
        if source in things:
            if source in taken:
                other = label(seen, str(taken[source]))
                raise RefusalError(
                    "conflict",
                    f"{other} is already using the {label(seen, source)}. "
                    "Do you want to help them, or use something else?",
                    CLARIFY,
                )
            if any(e["source"] == source for e in found):
                raise RefusalError(
                    "conflict",
                    f"The {label(seen, source)} can only do one thing at a time. "
                    "Which comes first?",
                    CLARIFY,
                )
        found.append({"op": op, "target": target, "source": source})
    return found


def _nothing_to_use(seen: dict[str, Any], things: set[str]) -> str:
    here = [label(seen, t["id"]) for t in seen["objects"] if t["id"] in things]
    if not here:
        return "That isn't here to use. What else could you try?"
    return f"That isn't here to use. Within reach: {', '.join(here[:6])}."

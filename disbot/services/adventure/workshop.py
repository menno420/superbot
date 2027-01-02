"""Private drafts and confirmed builds over Concept and Roster.

One synchronous writer per private roster. The host supplies identity, progression
receipts and trusted storage. Never accept a player upload as a ledger. Only the
explicitly requested mechanics can be reviewed. Free prose, including the eight
structured examples in Concept, never installs a rule or trigger.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import asdict, dataclass
from types import MappingProxyType
from typing import Any

from services.adventure.concept import (
    Ability,
    Concept,
    Revision,
    Roster,
    _positive,
    _text,
    _unique,
)
from services.adventure.heroes import SKILLS

POWERS = ("phase", "telekinesis", "overload")
Record = dict[str, Any]


@dataclass(frozen=True, repr=False)
class Build:
    """Immutable snapshot. Later edits and receipts cannot alter a journey."""

    guild_id: int
    owner_id: int
    revision: Revision
    powers: tuple[str, ...]
    points: Mapping[str, int]

    def __post_init__(self) -> None:
        _positive(self.guild_id)
        _positive(self.owner_id)
        _positive(self.revision.character_id)
        _positive(self.revision.number)
        _check_powers(self.powers)
        points = dict(self.points)
        if points.keys() != SKILLS.keys() or any(
            type(n) is not int or n < self.revision.concept.allocation[skill]
            for skill, n in points.items()
        ):
            raise ValueError("Invalid confirmed points.")
        object.__setattr__(self, "points", MappingProxyType(points))


def _fields(c: Concept) -> Record:
    return dict(
        name=c.name,
        hero=c.hero,
        reasoning=c.reasoning,
        allocation=dict(c.allocation),
        abilities=[asdict(a) for a in c.abilities],
    )


def _concept(fields: Record) -> Concept:
    try:
        abilities = fields["abilities"]
        if not isinstance(abilities, list) or len(abilities) > 8:
            raise ValueError("Use up to eight structured examples.")
        return Concept(
            **{**fields, "abilities": tuple(Ability(**a) for a in abilities)}
        )
    except (KeyError, TypeError) as exc:
        raise ValueError("Unknown draft field or invalid suggestion.") from exc


def _validate_review(data: Record, powers: tuple[str, ...]) -> bool:
    if data.keys() != {"verdict", "reasons", "effects"}:
        raise ValueError("Missing or unexpected review field.")
    reasons = data["reasons"]
    effects = data["effects"]
    if not isinstance(reasons, list) or len(reasons) > 8:
        raise ValueError("Expected short review reasons.")
    for reason in reasons:
        _text(reason, 600)
    if not isinstance(effects, list) or len(effects) > len(powers):
        raise ValueError("Unsupported or repeated effect.")
    remaining = list(powers)
    for effect in effects:
        if (
            not isinstance(effect, dict)
            or effect != {"op": effect.get("op"), "target": "self", "source": "innate"}
            or effect["op"] not in remaining
        ):
            raise ValueError("Unsupported or repeated effect.")
        remaining.remove(effect["op"])
    if data["verdict"] in ("revise", "unmodelled"):
        return False
    if data["verdict"] != "accept" or remaining:
        raise ValueError("Review all requested powers together.")
    return True


@dataclass(frozen=True, repr=False)
class Draft:
    """Detached, private view of one character, including a resumable suggestion."""

    revision: Revision
    powers: tuple[str, ...]
    extra: Mapping[str, int]
    reviewed: bool
    reply: str = ""
    reasons: tuple[str, ...] = ()
    suggestion: Concept | None = None


class Workshop:
    """One current draft per character. Chat suggestions require a manual edit."""

    def __init__(self, guild_id: int, owner_id: int):
        self._roster = Roster(guild_id, owner_id)
        self._events: list[Record] = []
        self._pending: dict[int, tuple[Record, Record]] = {}
        self._history: dict[int, list[str]] = {}
        self._powers: dict[int, tuple[str, ...]] = {}
        self._extra: dict[int, dict[str, int]] = {}
        self._reviewed: dict[int, Revision] = {}
        self._approved: dict[tuple[int, int], Build] = {}
        self._receipts: dict[str, tuple[int | None, int]] = {}

    def _authorize(self, guild: int, actor: int) -> None:
        self._roster._authorize(guild, actor)
        if len(self._events) >= 256:
            raise ValueError("This private roster is full.")

    def budget(self, guild: int, actor: int, character_id: int) -> int:
        """Allocation pool for this character. A shared receipt is available to each."""
        self._roster._authorize(guild, actor)
        _positive(character_id)
        return 100 + sum(
            amount
            for key, amount in self._receipts.values()
            if key is None or key == character_id
        )

    def credit(
        self,
        guild: int,
        actor: int,
        receipt: str,
        amount: int,
        *,
        character_id: int | None = None,
    ) -> bool:
        """Host-only synthetic evidence. None unlocks points for all, including future characters."""
        self._authorize(guild, actor)
        _text(receipt, 100)
        _positive(amount)
        if amount > 1000:
            raise ValueError("Too many points in one preview receipt.")
        if (
            character_id is not None
            and self.current(guild, actor, character_id) is None
        ):
            raise ValueError("A personal gain needs a confirmed character.")
        if receipt in self._receipts:
            if self._receipts[receipt] != (character_id, amount):
                raise ValueError("Conflicting receipt.")
            return False
        self._receipts[receipt] = (character_id, amount)
        self._events.append(
            dict(op="credit", character=character_id, receipt=receipt, amount=amount)
        )
        return True

    def edit(
        self,
        guild: int,
        actor: int,
        character_id: int,
        concept: Concept,
        *,
        seen: int,
        powers: tuple[str, ...] = (),
        extra: Mapping[str, int] | None = None,
    ) -> Revision:
        self._authorize(guild, actor)
        _check_powers(powers)
        if extra is not None and not isinstance(extra, Mapping):
            raise ValueError("Allocate extra points by skill.")
        bonus = dict(extra or {})
        if (
            not bonus.keys() <= SKILLS.keys()
            or any(type(n) is not int or n < 0 for n in bonus.values())
            or sum(bonus.values()) + 100 > self.budget(guild, actor, character_id)
        ):
            raise ValueError("Invalid allocation of unlocked points.")
        revision = self._roster.propose(guild, actor, character_id, concept, seen=seen)
        self._powers[character_id] = powers
        self._extra[character_id] = bonus
        self._reviewed.pop(character_id, None)
        self._pending.pop(character_id, None)
        self._events.append(
            dict(
                op="edit",
                character=character_id,
                seen=seen,
                concept=_fields(concept),
                powers=list(powers),
                extra=bonus,
            )
        )
        return revision

    def _draft(self, guild: int, actor: int, character_id: int) -> Revision:
        rev = self._roster.current(guild, actor, character_id, draft=True)
        if not rev:
            raise ValueError("Create a draft first.")
        return rev

    def drafts(self, guild: int, actor: int) -> dict[int, Draft]:
        """Return the latest version for each character, never pending requests."""
        self._roster._authorize(guild, actor)
        latest = {
            e["character"]: e
            for e in self._events
            if e["op"] in ("edit", "interview", "review", "basic")
        }
        result = {}
        for key, event in latest.items():
            rev = self._draft(guild, actor, key)
            reply = event.get("reply", {})
            data = reply.get("data", {})
            suggestion = None
            if event["op"] == "interview" and data.get("changes"):
                suggestion = _concept({**_fields(rev.concept), **data["changes"]})
            result[key] = Draft(
                rev,
                self._powers[key],
                MappingProxyType(self._extra[key]),
                self._reviewed.get(key) is rev,
                reply.get("message", ""),
                tuple(data.get("reasons", ())),
                suggestion,
            )
        return result

    def review_basic(
        self, guild: int, actor: int, character_id: int, *, seen: int
    ) -> None:
        """Player review of stats and fiction only. Never grant a power locally."""
        self._authorize(guild, actor)
        rev = self._draft(guild, actor, character_id)
        if type(seen) is not int or seen != rev.number or self._powers[character_id]:
            raise ValueError("Review the latest draft without requested powers.")
        self._pending.pop(character_id, None)
        self._reviewed[character_id] = rev
        self._events.append(dict(op="basic", character=character_id, seen=seen))

    def request(
        self, guild: int, actor: int, character_id: int, kind: str, text: str
    ) -> Record:
        """Give the adapter a detached owner-only payload. Keep request identity locally."""
        self._authorize(guild, actor)
        rev = self._draft(guild, actor, character_id)
        _text(text, 1200)
        if kind not in ("interview", "review"):
            raise ValueError("Expected an interview or a review.")
        powers = list(self._powers[character_id])
        request = dict(
            v=1,
            kind=kind,
            revision=rev.number,
            text=text,
            draft=dict(
                **_fields(rev.concept),
                powers=powers,
                extra=dict(self._extra[character_id]),
            ),
            scene={},
            allowed={"effects": list(powers)},
            history=list(self._history.get(character_id, [])),
        )
        if kind == "interview":
            request["allowed"]["fields"] = ["name", "reasoning"]
        self._pending[character_id] = request, deepcopy(request)
        return request

    def _answer(
        self,
        guild: int,
        actor: int,
        character_id: int,
        kind: str,
        request: Record,
        reply: Record,
    ) -> tuple[Revision, Record]:
        self._authorize(guild, actor)
        rev = self._draft(guild, actor, character_id)
        pending = self._pending.get(character_id)
        if (
            not pending
            or pending[0] is not request
            or pending[1]["kind"] != kind
            or json.dumps(request, sort_keys=True)
            != json.dumps(pending[1], sort_keys=True)
        ):
            raise ValueError("Stale workshop request.")
        if (
            not isinstance(reply, dict)
            or reply.keys() != {"v", "kind", "revision", "status", "message", "data"}
            or type(reply["v"]) is not int
            or reply["v"] != 1
            or reply["kind"] != kind
            or type(reply["revision"]) is not int
            or reply["revision"] != rev.number
            or not (
                reply["status"] == "propose"
                or (
                    kind == "interview"
                    and reply["status"] == "clarify"
                    and reply["data"] == {}
                )
            )
            or not isinstance(reply["data"], dict)
        ):
            raise ValueError("No current proposal. Edit manually or ask again.")
        if not isinstance(reply["message"], str) or len(reply["message"]) > 1200:
            raise ValueError("Invalid response message.")
        return rev, reply["data"]

    def _record(self, character_id: int, request: Record, reply: Record) -> None:
        self._pending.pop(character_id)
        self._reviewed.pop(character_id, None)
        history = self._history.setdefault(character_id, [])
        history.extend((request["text"][:300], reply["message"][:300]))
        del history[:-4]
        self._events.append(
            dict(
                op=request["kind"],
                character=character_id,
                text=request["text"],
                reply=deepcopy(reply),
            )
        )

    def interview(
        self, guild: int, actor: int, character_id: int, request: Record, reply: Record
    ) -> Concept:
        rev, data = self._answer(
            guild, actor, character_id, "interview", request, reply
        )
        if reply["status"] == "clarify":
            _text(reply["message"], 1200)
            self._record(character_id, request, reply)
            return rev.concept
        if (
            data.keys() != {"changes"}
            or not isinstance(data["changes"], dict)
            or not data["changes"].keys() <= set(request["allowed"]["fields"])
        ):
            raise ValueError("Expected suggested edits.")
        suggestion = _concept({**_fields(rev.concept), **data["changes"]})
        self._record(character_id, request, reply)
        return suggestion

    def review(
        self, guild: int, actor: int, character_id: int, request: Record, reply: Record
    ) -> tuple[str, ...]:
        rev, data = self._answer(guild, actor, character_id, "review", request, reply)
        powers = self._powers[character_id]
        accepted = _validate_review(data, powers)
        self._record(character_id, request, reply)
        if not accepted:
            raise RevisionNeededError(
                "Revise this draft or keep unsupported wishes as fiction."
            )
        self._reviewed[character_id] = rev
        return powers

    def confirm(self, guild: int, actor: int, character_id: int, *, seen: int) -> Build:
        self._authorize(guild, actor)
        rev = self._draft(guild, actor, character_id)
        if (
            type(seen) is not int
            or seen != rev.number
            or self._reviewed.get(character_id) is not rev
            or character_id in self._pending
        ):
            raise ValueError("Review the latest draft before confirming.")
        extra = self._extra[character_id]
        points = {
            skill: n + extra.get(skill, 0)
            for skill, n in rev.concept.allocation.items()
        }
        build = Build(guild, actor, rev, self._powers[character_id], points)
        self._roster.confirm(guild, actor, rev)
        self._approved[character_id, rev.number] = build
        del self._reviewed[character_id]
        self._events.append(dict(op="confirm", character=character_id, seen=seen))
        return build

    def current(self, guild: int, actor: int, character_id: int) -> Build | None:
        rev = self._roster.current(guild, actor, character_id)
        return self._approved[character_id, rev.number] if rev else None

    def pinned(self, guild: int, actor: int, character_id: int, number: int) -> Build:
        """Resolve exactly the confirmed revision stored with a journey."""
        self._roster._authorize(guild, actor)
        try:
            return self._approved[_positive(character_id), _positive(number)]
        except KeyError as exc:
            raise ValueError("No matching confirmed build.") from exc

    def to_json(self, guild: int, actor: int) -> str:
        self._roster._authorize(guild, actor)
        return json.dumps(
            dict(v=1, guild=guild, owner=actor, events=self._events), sort_keys=True
        )

    @classmethod
    def from_json(cls, guild: int, actor: int, raw: str) -> Workshop:
        """Replay the trusted local log. Requests in flight do not survive restart."""
        if not isinstance(raw, str) or len(raw) > 32_000_000:
            raise ValueError("Invalid workshop log.")
        workshop = cls(guild, actor)
        try:
            data = json.loads(raw, object_pairs_hook=_unique)
            workshop._roster._authorize(data["guild"], data["owner"])
            for event in data["events"]:
                workshop._replay(guild, actor, event)
            if workshop.to_json(guild, actor) != json.dumps(data, sort_keys=True):
                raise ValueError("Invalid workshop log.")
        except (TypeError, KeyError, ValueError, RecursionError) as exc:
            raise ValueError("Invalid workshop log.") from exc
        return workshop

    def _replay(self, guild: int, actor: int, event: Record) -> None:
        op = event["op"]
        key = event["character"]
        if op == "credit":
            self.credit(
                guild, actor, event["receipt"], event["amount"], character_id=key
            )
        elif op == "edit":
            self.edit(
                guild,
                actor,
                key,
                _concept(event["concept"]),
                seen=event["seen"],
                powers=tuple(event["powers"]),
                extra=event["extra"],
            )
        elif op == "basic":
            self.review_basic(guild, actor, key, seen=event["seen"])
        elif op == "confirm":
            self.confirm(guild, actor, key, seen=event["seen"])
        elif op in ("interview", "review"):
            request = self.request(guild, actor, key, op, event["text"])
            if op == "interview":
                self.interview(guild, actor, key, request, event["reply"])
            else:
                try:
                    self.review(guild, actor, key, request, event["reply"])
                except RevisionNeededError:
                    pass
        else:
            raise ValueError("Unknown event.")


class RevisionNeededError(ValueError):
    """The review was valid but the draft is not accepted yet."""


def _check_powers(powers: tuple[str, ...]) -> None:
    if (
        not isinstance(powers, tuple)
        or len(powers) > len(POWERS)
        or any(p not in POWERS for p in powers)
        or len(set(powers)) != len(powers)
    ):
        raise ValueError(
            "Choose distinct supported powers. Describe other wishes as fiction."
        )

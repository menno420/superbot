"""The request and reply of :func:`propose`, and what may cross that boundary.

Everything is a JSON value. The request is checked and copied, so nothing a
provider does can reach the caller's objects. Nothing here imports the bot.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

VERSION = 1
KINDS = ("interview", "review", "action", "story", "narrate")
PROPOSE, CLARIFY = "propose", "clarify"
UNSUPPORTED, UNAVAILABLE = "unsupported", "unavailable"
STATUSES = (PROPOSE, CLARIFY, UNSUPPORTED, UNAVAILABLE)

#: Why there is no proposal. Safe to log and count: none carries player text.
REASONS = (
    "bad_request",
    "off",
    "quota",
    "refused",
    "timeout",
    "provider_error",
    "provider_empty",
    "malformed",
    "not_allowed",
    "bad_reference",
    "no_resource",
    "conflict",
    "impossible",
    "unmodelled",
    "question",
    "nothing_to_tell",
    "ungrounded",
    "unplayable",
)

MAX_TEXT = 2000  # what a player typed
MAX_MESSAGE = 900  # what a player reads
_LIMITS = {"draft": 12_000, "scene": 12_000, "allowed": 4_000, "history": 6_000}
_MAX_DEPTH = 8
_MAX_HISTORY = 12
_FIELDS = ("v", "kind", "revision", "text", "draft", "scene", "allowed", "history")


class BadRequestError(ValueError):
    """The caller sent something outside the contract."""


class UnavailableError(Exception):
    """A provider bridge raises this to say why there is no answer."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class RefusalError(Exception):
    """No proposal: a status, a safe reason code and what to tell the player."""

    def __init__(self, reason: str, message: str, status: str = UNSUPPORTED) -> None:
        super().__init__(reason)
        self.reason, self.message, self.status = reason, message, status


@dataclass(frozen=True, repr=False)  # no repr: it holds private drafts
class Request:
    kind: str
    revision: int
    text: str
    draft: dict[str, Any]
    scene: dict[str, Any]
    allowed: dict[str, Any]
    history: list[str]


def _depth(value: Any, left: int = _MAX_DEPTH) -> None:
    if isinstance(value, dict | list):
        if not left:
            raise BadRequestError("nested too deep")
        for inner in value.values() if isinstance(value, dict) else value:
            _depth(inner, left - 1)


def plain_json(value: Any, most: int) -> Any:
    """A private copy of a JSON value of at most this many characters."""
    _depth(value)
    try:
        written = json.dumps(value, allow_nan=False, ensure_ascii=False)
        written.encode("utf-8")  # a lone surrogate can't be sent anywhere
    except (TypeError, ValueError) as exc:
        raise BadRequestError("not a JSON value") from exc
    if len(written) > most:
        raise BadRequestError("too long")
    return json.loads(written)


def read(request: Any) -> Request:
    """The request, checked (raises :class:`BadRequestError`)."""
    if not isinstance(request, dict) or set(request) != set(_FIELDS):
        raise BadRequestError("fields")
    if type(request["v"]) is not int or request["v"] != VERSION:
        raise BadRequestError("version")
    kind, revision, text = request["kind"], request["revision"], request["text"]
    if kind not in KINDS:
        raise BadRequestError("kind")
    if type(revision) is not int or revision < 0:
        raise BadRequestError("revision")
    if not isinstance(text, str) or len(text) > MAX_TEXT:
        raise BadRequestError("text")
    parts = {}
    for name, most in _LIMITS.items():
        wanted = list if name == "history" else dict
        if not isinstance(request[name], wanted):
            raise BadRequestError(name)
        parts[name] = plain_json(request[name], most)
    history = parts["history"]
    if len(history) > _MAX_HISTORY or not all(isinstance(h, str) for h in history):
        raise BadRequestError("history")
    return Request(kind, revision, text.strip(), **parts)


def reply(
    kind: str,
    revision: int,
    status: str,
    message: str,
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "v": VERSION,
        "kind": kind,
        "revision": revision,
        "status": status,
        "message": message[:MAX_MESSAGE],
        "data": data if status == PROPOSE and data is not None else {},
    }


# ------------------------------------------------------- what a model may see

_MENTION = re.compile(r"<(?:@[!&]?|#)\d+>")
_SNOWFLAKE = re.compile(r"\d{15,21}")
_IDENTITY = frozenset(
    {"owner", "owner_id", "user_id", "guild_id", "channel_id", "member_id", "token"},
)


def _identity(key: str) -> bool:
    return key in _IDENTITY or key.endswith("_id") or bool(_SNOWFLAKE.search(key))


def scrub(value: Any) -> Any:
    """Without Discord ids: they are nobody's business outside the bot."""
    if isinstance(value, str):
        return _SNOWFLAKE.sub("", _MENTION.sub("someone", value))
    if type(value) is int and abs(value) >= 10**14:
        return 0
    if isinstance(value, list):
        return [scrub(v) for v in value]
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items() if not _identity(k)}
    return value


_ENTITY = (
    "id",
    "label",
    "side",
    "description",
    "conditions",
    "abilities",
    "resources",
    "innate",
)
_OBJECT = (
    "id",
    "label",
    "description",
    "conditions",
    "held_by",
    "available",
    "exit",
    "uses",
    "resources",
)
_ABILITY = ("id", "label", "description", "uses")
_EVENT = ("id", "text")
_PENDING = ("actor", "op", "target", "source")
_ID = re.compile(r"[A-Za-z0-9_\-]{1,40}\Z")


def _records(scene: dict[str, Any], name: str, fields: tuple[str, ...]) -> list[dict]:
    found = scene.get(name, [])
    if not isinstance(found, list) or not all(isinstance(r, dict) for r in found):
        raise BadRequestError(name)
    return [{f: r[f] for f in fields if f in r} for r in found]


def view(scene: dict[str, Any]) -> dict[str, Any]:
    """Only the fields this package knows; anything else stays with the caller.

    So a scene with ``hidden`` or ``enemy_plan`` in it never reaches a model.
    """
    seen: dict[str, Any] = {
        "entities": _records(scene, "entities", _ENTITY),
        "objects": _records(scene, "objects", _OBJECT),
    }
    ids = []
    for record in (*seen["entities"], *seen["objects"]):
        if not isinstance(record.get("id"), str) or not _ID.match(record["id"]):
            raise BadRequestError("id")
        if not isinstance(record.get("label"), str) or not record["label"].strip():
            raise BadRequestError("label")
        for part, shape in (("abilities", list), ("resources", dict)):
            if not isinstance(record.get(part, shape()), shape):
                raise BadRequestError(part)
        if "abilities" in record:
            abilities = _records(record, "abilities", _ABILITY)
            if not all(isinstance(a.get("id"), str) for a in abilities):
                raise BadRequestError("abilities")
            record["abilities"] = abilities
        ids.append(record["id"])
    if len(ids) != len(set(ids)) or {"self", "innate"} & set(ids):
        raise BadRequestError("duplicate or reserved id")
    if events := _records(scene, "events", _EVENT):
        for event in events:
            if not all(isinstance(event.get(f), str) and event[f] for f in _EVENT):
                raise BadRequestError("events")
        seen["events"] = events
    # An ability with the id of a thing would make a source mean two things.
    theirs = {a["id"] for r in seen["entities"] for a in r.get("abilities", [])}
    if theirs & ({*ids, "self", "innate", "party"}):
        raise BadRequestError("ability id")
    if pending := _records(scene, "pending", _PENDING):
        if not all(isinstance(v, str) for p in pending for v in p.values()):
            raise BadRequestError("pending")
        seen["pending"] = pending
    for name in ("title", "text", "actor"):
        if name in scene:
            if not isinstance(scene[name], str):
                raise BadRequestError(name)
            seen[name] = scene[name]
    if "observed" in scene:
        observed = scene["observed"]
        if not isinstance(observed, list) or not all(
            isinstance(o, str) for o in observed
        ):
            raise BadRequestError("observed")
        seen["observed"] = observed
    return seen

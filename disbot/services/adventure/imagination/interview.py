"""The private character interview: one question at a time, edits only proposed."""

from __future__ import annotations

from typing import Any

from services.adventure.imagination import decode, prompts
from services.adventure.imagination.contract import (
    CLARIFY,
    PROPOSE,
    RefusalError,
    Request,
    scrub,
)

FIELDS = (
    "name",
    "background",
    "reasoning",
    "origin",
    "abilities",
    "limitations",
    "exceptions",
    "drawbacks",
    "look",
)
#: Never proposed, also when a caller offers them.
FORBIDDEN = frozenset(
    {
        "owner",
        "owner_id",
        "user_id",
        "guild_id",
        "identity",
        "id",
        "budget",
        "allocation",
        "points",
        "stats",
        "level",
        "roll",
        "permissions",
        "policy",
        "revision",
        "hidden",
    },
)
_MAX_VALUE = 600
#: The character workshop's draft has its own limits and structured abilities.
#: Class and point allocation are the player's.
_WORKSHOP = {"name": 60, "reasoning": 1200, "abilities": 300}
_MAX_ABILITIES = 8
_ENOUGH = "That's enough to play. Ask for a review when you like."

_TASK = """\
You are helping one player invent a character, in private. Character creation is a \
game: be an imaginative, sceptical partner who likes unusual ideas.

Read draft first. It is the latest version, edited by hand: where it differs from \
anything in history or from what you said before, the draft wins. history holds \
earlier lines, oldest first: the player's and your own.

Ask ONE question, the one whose answer matters most now: where a power comes from, \
what it can touch, how far it reaches, its exceptions, how it works together with the \
other abilities, or what can go wrong. When the player argues against your doubt and \
the fiction holds, say so and let it stand. Drawbacks follow from the fiction: \
usually one or two for a powerful character, sometimes none for an ordinary one. Do \
not ask a farmer for a list of weaknesses. Never say a power will work in play; a \
review decides what the game can run.

changes: suggestions only, each for one field in allowed_fields, in the player's own \
words where you can. A value replaces the whole field, so include what should stay. \
Suggest nothing they did not say or clearly imply; leave changes empty when you only \
have a question. ready: true when nothing important is open."""

_ABILITIES_TASK = """\


abilities is a list of proposal and limitation pairs. To change it, give the whole \
new list: keep every existing proposal word for word (only the player removes one); \
you may rewrite a limitation the player argued, or add what they described. Give an \
empty list to leave it as it is."""


def _workshop(request: Request) -> bool:
    return "allocation" in request.draft and "hero" in request.draft


def _fields(request: Request) -> list[str]:
    known = tuple(_WORKSHOP) if _workshop(request) else FIELDS
    offered = request.allowed.get("fields", known)
    if not isinstance(offered, list | tuple):
        offered = known
    return [
        f
        for f in offered
        if isinstance(f, str)
        and f not in FORBIDDEN
        and (f in _WORKSHOP or not _workshop(request))
    ]


def _structured(request: Request) -> bool:
    return _workshop(request) and "abilities" in _fields(request)


def _plain_fields(request: Request) -> list[str]:
    structured = _structured(request)
    return [f for f in _fields(request) if not (structured and f == "abilities")]


def prompt(request: Request) -> dict[str, Any]:
    structured = _structured(request)
    allowed = _plain_fields(request)
    form = {
        "reply": prompts.STRING,
        "question": prompts.STRING,
        "changes": prompts.array(field=prompts.words(allowed), value=prompts.STRING),
        "ready": prompts.BOOL,
    }
    if structured:
        form["abilities"] = prompts.array(
            proposal=prompts.STRING,
            limitation=prompts.STRING,
        )
    return prompts.build(
        "interview",
        request,
        _TASK + (_ABILITIES_TASK if structured else ""),
        scrub(
            {
                "draft": request.draft,
                "history": request.history,
                "player_says": request.text,
                "allowed_fields": allowed,
            },
        ),
        form,
        tokens=900,
        seconds=20.0,
    )


def _abilities(request: Request, raw: Any) -> list[dict[str, str]]:
    """The new list, or empty for no change; nothing the player wrote is dropped."""
    found = []
    for item in decode.listing(raw, _MAX_ABILITIES):
        item = decode.fields(item, "proposal", "limitation")
        found.append(
            {
                k: decode.text(item[k], _WORKSHOP["abilities"])
                for k in ("proposal", "limitation")
            },
        )
    old = request.draft.get("abilities")
    old = [a for a in old if isinstance(a, dict)] if isinstance(old, list) else []
    if not found or found == old:
        return []
    kept = {a["proposal"] for a in found}
    for ability in old:
        wrote = ability.get("proposal")
        if isinstance(wrote, str) and " ".join(decode.strip(wrote).split()) not in kept:
            raise RefusalError(
                "not_allowed",
                "The AI tried to drop one of your abilities. Nothing changed.",
            )
    return found


def _one_question(question: str) -> str:
    end = question.find("?")
    return question if end < 0 else question[: end + 1]


async def read(request: Request, raw: Any) -> tuple[str, str, dict[str, Any], str]:
    structured = _structured(request)
    names = ("reply", "question", "changes", "ready")
    answer = decode.fields(raw, *names, *(("abilities",) if structured else ()))
    said = decode.text(answer["reply"], 300, empty=True)
    question = _one_question(decode.text(answer["question"], 300, empty=True))
    if type(answer["ready"]) is not bool:
        raise decode.bad()
    allowed = _plain_fields(request)
    changes: dict[str, Any] = {}
    for change in decode.listing(answer["changes"], len(FIELDS)):
        change = decode.fields(change, "field", "value")
        field = change["field"]
        if field not in allowed:
            raise RefusalError(
                "not_allowed",
                "The AI tried to change something only you or the game can. "
                "Nothing changed.",
            )
        if field in changes:
            raise decode.bad()
        most = _WORKSHOP[field] if _workshop(request) else _MAX_VALUE
        changes[field] = decode.text(change["value"], most)
    if structured and (found := _abilities(request, answer["abilities"])):
        changes["abilities"] = found
    message = " ".join(part for part in (said, question) if part)
    if not message and answer["ready"]:
        message = _ENOUGH
    if not changes:
        if not message:
            raise decode.bad()
        return CLARIFY, message, {}, "question"
    message = message or "Here is what I would add. Keep, change or drop it."
    return PROPOSE, message, {"changes": changes}, ""

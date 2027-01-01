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

_TASK = """\
You are helping one player invent a character, in private. Character creation is a \
game: be an imaginative, sceptical partner who likes unusual ideas.

Read draft first. It is the latest version, edited by hand: where it differs from \
anything in history or from what you said before, the draft wins.

Ask ONE question, the one whose answer matters most now: where a power comes from, \
what it can touch, how far it reaches, its exceptions, how it works together with the \
other abilities, or what can go wrong. When the player argues against your doubt and \
the fiction holds, say so and let it stand. Drawbacks follow from the fiction: \
usually one or two for a powerful character, sometimes none for an ordinary one. Do \
not ask a farmer for a list of weaknesses.

changes: suggestions only, each for one field in allowed_fields, in the player's own \
words where you can. Suggest nothing they did not say or clearly imply; leave changes \
empty when you only have a question. ready: true when nothing important is open."""


def _fields(request: Request) -> list[str]:
    offered = request.allowed.get("fields", FIELDS)
    if not isinstance(offered, list | tuple):
        offered = FIELDS
    return [f for f in offered if isinstance(f, str) and f not in FORBIDDEN]


def prompt(request: Request) -> dict[str, Any]:
    allowed = _fields(request)
    return prompts.build(
        "interview",
        _TASK,
        scrub(
            {
                "draft": request.draft,
                "history": request.history,
                "player_says": request.text,
                "allowed_fields": allowed,
            },
        ),
        {
            "reply": prompts.STRING,
            "question": prompts.STRING,
            "changes": prompts.array(
                field=prompts.words(allowed), value=prompts.STRING
            ),
            "ready": prompts.BOOL,
        },
        tokens=700,
        seconds=20.0,
    )


def _one_question(question: str) -> str:
    end = question.find("?")
    return question if end < 0 else question[: end + 1]


async def read(request: Request, raw: Any) -> tuple[str, str, dict[str, Any], str]:
    answer = decode.fields(raw, "reply", "question", "changes", "ready")
    said = decode.text(answer["reply"], 300, empty=True)
    question = _one_question(decode.text(answer["question"], 300, empty=True))
    if type(answer["ready"]) is not bool:
        raise decode.bad()
    allowed, changes = _fields(request), {}
    for change in decode.listing(answer["changes"], len(FIELDS)):
        change = decode.fields(change, "field", "value")
        if change["field"] not in allowed:
            raise RefusalError(
                "not_allowed",
                "The AI tried to change something only you or the game can. "
                "Nothing changed.",
            )
        if change["field"] in changes:
            raise decode.bad()
        changes[change["field"]] = decode.text(change["value"], _MAX_VALUE)
    message = " ".join(part for part in (said, question) if part)
    if not changes:
        if not message:
            raise decode.bad()
        return CLARIFY, message, {}, "question"
    message = message or "Here is what I would add. Keep, change or drop it."
    return PROPOSE, message, {"changes": changes}, ""

"""The AI side of Adventure: it proposes, the game decides.

:func:`propose` takes a request dictionary and an injected ``generate``, and gives
back a proposal, a question or an honest "no". It calls no provider by itself,
keeps nothing, writes nothing and changes no game. See ``README.md`` here.
"""

from __future__ import annotations

import asyncio
import copy
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from services.adventure.imagination import (
    action,
    contract,
    interview,
    narrate,
    review,
    story,
)
from services.adventure.imagination.contract import (
    KINDS,
    REASONS,
    STATUSES,
    VERSION,
    BadRequestError,
    RefusalError,
    UnavailableError,
)

logger = logging.getLogger("bot.services.adventure.imagination")

Generate = Callable[[dict[str, Any]], Awaitable[Any]]

_KIND = {
    "interview": interview,
    "review": review,
    "action": action,
    "story": story,
    "narrate": narrate,
}
_NO_ANSWER = {
    "off": "The AI is off here. Everything still works by hand and with the buttons.",
    "quota": "The AI has done all it can for now. Carry on by hand or with the buttons.",
    "refused": "The AI would not answer that. Try other words, or use the buttons.",
    "timeout": "The AI took too long. Nothing changed; carry on by hand.",
    "provider_error": "The AI can't be reached. Nothing changed; carry on by hand.",
    "provider_empty": "The AI gave no answer. Nothing changed; carry on by hand.",
}
_MAX_ANSWER = 40_000  # characters


async def propose(
    request: dict[str, Any],
    *,
    generate: Generate,
    report: Callable[[str], None] | None = None,
    deferred_screen: bool = False,
) -> dict[str, Any]:
    """One request, at most one call of *generate*, never a retry.

    *report* gets the reason code (:data:`REASONS`) when there is no proposal.
    """

    def done(status: str, message: str, data: Any, reason: str) -> dict[str, Any]:
        if reason:
            logger.info("adventure imagination %s: %s", kind, reason)
            if report is not None:
                report(reason)
        return contract.reply(kind, revision, status, message, data)

    kind, revision = _echo(request)
    try:
        checked = contract.read(request)
        handler = _KIND[checked.kind]
        prompt = handler.prompt(checked)
    except BadRequestError:
        return done(
            contract.UNSUPPORTED, "That request could not be read.", {}, "bad_request"
        )
    except RefusalError as no:
        return done(no.status, no.message, {}, no.reason)

    fallback = narrate.written(checked) if checked.kind == "narrate" else ""
    try:
        # A deferred workshop callback screens the input before generation.
        # Its caller still caps the entire proposal at 30s. The provider
        # receives the original budget, never the screening allowance.
        deadline = prompt["timeout_seconds"] + (12 if deferred_screen else 0)
        raw = await asyncio.wait_for(generate(copy.deepcopy(prompt)), deadline)
    except (asyncio.TimeoutError, TimeoutError):  # two classes on 3.10
        return _silent(done, "timeout", fallback)
    except Exception as exc:  # noqa: BLE001 — a failed provider is not a crash
        reason = getattr(exc, "reason", None)
        if not isinstance(reason, str) or reason not in _NO_ANSWER:
            reason = "provider_error"
        return _silent(done, reason, fallback)
    if raw is None:
        return _silent(done, "provider_empty", fallback)

    try:
        raw = contract.plain_json(raw, _MAX_ANSWER)
        status, message, data, reason = await handler.read(checked, raw)
    except RefusalError as no:
        message = no.message
        if fallback and no.status == contract.UNAVAILABLE:
            message = fallback
        return done(no.status, message, {}, no.reason)
    except BadRequestError:  # the answer is not a bounded JSON value
        return _silent(done, "malformed", fallback)
    except Exception as exc:  # noqa: BLE001 — never a traceback with a draft in it
        logger.warning("adventure imagination %s failed: %s", kind, type(exc).__name__)
        return _silent(done, "malformed", fallback)
    return done(status, message, data, reason)


def _echo(request: Any) -> tuple[str, int]:
    """Kind and revision for the reply, also of a request that is wrong."""
    got = request if isinstance(request, dict) else {}
    kind, revision = got.get("kind"), got.get("revision")
    return (
        kind if kind in KINDS else "",
        revision if type(revision) is int and revision >= 0 else 0,
    )


def _silent(done: Callable, reason: str, fallback: str) -> dict[str, Any]:
    message = fallback or _NO_ANSWER.get(
        reason,
        "The AI's answer could not be used. Nothing changed; carry on by hand.",
    )
    return done(contract.UNAVAILABLE, message, {}, reason)


__all__ = [
    "KINDS",
    "REASONS",
    "STATUSES",
    "VERSION",
    "Generate",
    "UnavailableError",
    "propose",
]

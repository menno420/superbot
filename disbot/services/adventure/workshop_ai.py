"""Consent-bound provider bridge for private drafts and the station encounter.

The view binds permission to the current player, channel, revision and submission.
Each attempt costs one guild Adventure text. Actions also consume the encounter's
allowance. This bridge cannot commit a character or turn.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from functools import partial

from core.runtime.ai.redaction import redact_payload
from services import ai_gateway as ai
from services.adventure import config, imagination, limits, modes, proposal
from services.adventure.encounter import ENGINE
from services.adventure.heroes import SKILLS
from services.adventure.imagination import UnavailableError
from services.adventure.proposal import Packet
from services.adventure.workshop import POWERS
from utils.db import adventure as db
from utils.db import pool

_TASK = ai.AITask.ADVENTURE_UNDERSTAND
_BUDGET = {"interview": 900, "review": 1200, "action": 400}
_RULES = """The station can run only the following choices when offered.
Keep the player's own method and ask when unclear. Never invent an item.
Engine conditions are already true this turn. Treat a reference to an
existing condition as context, not a second move. A teammate's distraction
can let this player bind the wheel in one action. Do not assume a binding
succeeded when the wheel is free. Never decide success or a roll.
Use exactly these op / target / source combinations:
distract / engine / the value of scene.actor for a diversion it can hear;
immobilize / engine / chain to bind the drive wheel to the emergency brake;
vent / engine / valve to empty the steam supply through the pressure valve;
escape / party / exit for the party leaving together.
If the proposed method needs a different effect, say unmodelled."""
_BUILD = """The station models phase as inability to grip the chain or valve,
telekinesis as one attempt to move the chain even while phased, and overload
as two boosted checks followed by health costs on further checks.
Ask whether the fiction supports those mechanics. Other ideas remain story only.
Use target self and source innate for each justified requested power in review."""


def _safe(value: Packet, limit: int) -> str:
    # Moderation is a provider boundary too. Check keys as well as values.
    text = json.dumps(value, ensure_ascii=False, allow_nan=False)
    if (
        len(text.encode()) > limit
        or redact_payload(text).replacements
        or redact_payload(value).replacements
    ):
        raise ValueError("Private or oversized content.")
    return text


def _station(packet: Packet) -> bool:
    """Only public labels. Never forward a roster or the other player's history."""
    scene = packet["scene"]
    actor = f"player_{packet['revision'] % 2 + 1}"
    labels = {"exit": "Exit", "chain": "Brake chain", "valve": "Pressure valve"}
    conditions = scene["entities"][0].get("conditions", [])
    return (
        conditions in ([], ["distracted"], ["wheel bound"])
        and not packet["draft"]
        and packet["allowed"].keys() == {"effects"}
        and set(packet["allowed"]["effects"])
        <= {"distract", "immobilize", "vent", "escape"}
        and scene.keys() == {"actor", "entities", "objects"}
        and scene["actor"] == actor
        and scene["entities"]
        == [
            {"id": "engine", "label": ENGINE.enemy.name, "conditions": conditions},
            {"id": actor, "label": "Acting player", "side": "party"},
        ]
        and all(
            item == {"id": item["id"], "label": labels[item["id"]]}
            for item in scene["objects"]
        )
    )


def _private(packet: Packet) -> bool:
    draft = packet["draft"]
    allowed = {"effects": draft["powers"]}
    if packet["kind"] == "interview":
        allowed["fields"] = ["name", "reasoning"]
    return (
        not packet["scene"]
        and draft.keys()
        == {"name", "hero", "reasoning", "allocation", "powers", "extra", "abilities"}
        and packet["allowed"] == allowed
        and set(draft["powers"]) <= set(POWERS)
        and all(isinstance(draft[key], str) for key in ("name", "hero", "reasoning"))
        and all(
            points.keys() <= SKILLS.keys()
            and all(type(n) is int for n in points.values())
            for points in (draft["allocation"], draft["extra"])
        )
        and all(
            item.keys() == {"proposal", "limitation"}
            and all(isinstance(x, str) for x in item.values())
            for item in draft["abilities"]
        )
    )


async def suggest(
    request: Packet,
    *,
    guild_id: int,
    channel_id: int,
    player_id: int,
    permitted_and_consented: Callable[[], Awaitable[bool]],
    reserve_action: Callable[[int], Awaitable[bool]] | None = None,
) -> Packet:
    """Check policy before each external call and again before showing a reply."""
    fallback = proposal._fallback(request if type(request) is dict else {})
    mode: ai.StoryMode | None = None
    generated = False

    async def current() -> ai.StoryMode:
        nonlocal mode
        if not await config.storyteller_is_on(guild_id, _TASK):
            raise PermissionError
        now = await modes.story_mode(guild_id, channel_id)
        if mode is not None and mode != now:
            raise PermissionError
        if await permitted_and_consented() is not True:
            raise PermissionError
        mode = now
        return now

    async def reserve() -> None:
        most = await limits.of_guild(guild_id)
        if min(most.texts_per_adventure, most.texts_a_day) > 0:
            if kind != "action" or (
                reserve_action is not None
                and await reserve_action(most.texts_per_adventure) is True
            ):
                async with pool.transaction() as conn:
                    if await db.count_ai_call_today(
                        guild_id, most.texts_a_day, conn=conn
                    ):
                        return
        fallback["message"] = (
            "No Adventure AI texts left here. Edit by hand or use a quick choice."
        )
        raise PermissionError

    async def check(text: str, phase: str) -> None:
        tone = await current()
        try:
            passed = await ai.story_text_allowed(text, tone, deferred=True)
        except (TimeoutError, asyncio.TimeoutError) as exc:
            fallback["message"] = (
                f"The story check timed out on the {phase}. Nothing changed. Try again later."
            )
            raise UnavailableError("timeout") from exc
        if passed is not True:
            fallback["message"] = (
                f"The story check didn't clear the {phase}. Try later or reword it."
            )
            raise UnavailableError("refused")

    async def generate(prompt: Packet) -> Packet:
        nonlocal generated
        payload = _safe(prompt["input"], 16000)
        await current()
        await reserve()
        await check(payload, "request")
        tone = await current()
        answer = await ai.execute(
            ai.AIRequest(
                context=ai.AIRequestContext(
                    task=_TASK,
                    scope=ai.AIScope.USER,
                    guild_id=guild_id,
                    channel_id=channel_id,
                    actor_id=player_id,
                    source="adventure",
                ),
                system_prompt=prompt["system"].removesuffix(
                    "\n\n" + modes.TONE[ai.StoryMode.STANDARD]
                )
                + "\n\n"
                + (_RULES if kind == "action" else _BUILD)
                + "\n\n"
                + modes.TONE[tone],
                payload=prompt["input"],
                response_schema=prompt["schema"],
                mode=ai.AIResponseMode.JSON,
                max_output_tokens=min(_BUDGET[kind], prompt["max_output_tokens"]),
                timeout_seconds=min(prompt["timeout_seconds"] - 2, 20.0),
            )
        )
        if answer.degraded or answer.task != _TASK or answer.data is None:
            raise ValueError("No suggestion.")
        generated = True
        return answer.data

    try:
        if any(type(n) is not int or n < 1 for n in (guild_id, channel_id, player_id)):
            return fallback
        packet = json.loads(_safe(request, 16000))
        kind = packet["kind"]
        if kind not in _BUDGET or not packet["text"].strip():
            return fallback
        if kind == "action":
            if reserve_action is None or not _station(packet):
                return fallback
            packet["history"] = []
        elif not _private(packet):
            return fallback
        reply = await proposal.ask(
            packet,
            generate=generate,
            propose=partial(imagination.propose, deferred_screen=True),
        )
        if generated and reply["status"] != "unavailable":
            await check(_safe(reply, 12000), "reply")
            await current()
            return reply
    except Exception:  # noqa: BLE001 - never echo text or leak a failed dependency
        pass
    return fallback

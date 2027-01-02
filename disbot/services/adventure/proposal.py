"""Experimental Adventure proposal seam. Nothing here commits a turn.

Only pass owner-authorized workshop text or a projection of the public scene.
The offline caller supplies a fake. The supervised entry below is deliberately
unwired and accepts only active game actions with a fresh access/consent check.
Story creation still goes through inventor, including its separate quota.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from importlib import import_module
from typing import Any, Protocol

from core.runtime.tasks import cancel_other

Packet = dict[str, Any]
Generate = Callable[[Packet], Awaitable[Packet]]
_KINDS = ("interview", "review", "action", "story", "narrate")
_REQUEST = {"v", "kind", "revision", "text", "draft", "scene", "allowed", "history"}
_RESPONSE = {"v", "kind", "revision", "status", "message", "data"}
_TIMEOUT = 30.0


class Propose(Protocol):
    async def __call__(self, request: Packet, *, generate: Generate) -> Packet: ...


def _json(packet: Packet, limit: int) -> str:
    """Bound a JSON exchange, including the partner's structured prompt."""
    if type(packet) is not dict:
        raise ValueError("Expected an object.")
    value = json.dumps(packet, allow_nan=False, ensure_ascii=False)
    if len(value.encode()) > limit:
        raise ValueError("Too much context.")
    return value


def _fallback(request: Packet) -> Packet:
    kind = request.get("kind")
    number = request.get("revision")
    return {
        "v": 1,
        "kind": kind if kind in _KINDS else "action",
        "revision": number if type(number) is int and number >= 0 else 0,
        "status": "unavailable",
        "message": "No suggestion this time. Edit by hand or use a quick choice.",
        "data": {},
    }


def _check(request: Packet) -> None:
    if (
        request.keys() != _REQUEST
        or type(request["v"]) is not int
        or request["v"] != 1
        or request["kind"] not in _KINDS
        or type(request["revision"]) is not int
        or request["revision"] < 0
        or not isinstance(request["text"], str)
        or len(request["text"]) > (200 if request["kind"] == "action" else 1200)
        or any(type(request[k]) is not dict for k in ("draft", "scene", "allowed"))
        or (request["draft"] and request["kind"] not in ("interview", "review"))
        or not isinstance(request["history"], list)
        or len(request["history"]) > 8
        or any(not isinstance(s, str) or len(s) > 500 for s in request["history"])
    ):
        raise ValueError("Invalid proposal request.")
    offered = request["allowed"].get("effects", [])
    if not isinstance(offered, list) or any(
        not isinstance(op, str) or not op for op in offered
    ):
        raise ValueError("Invalid effect list.")


def _checked(request: Packet, reply: Packet) -> Packet:
    # Imagination owns kind-specific parsing. Recheck the envelope and the
    # authority we offered, independently of any prompt or output schema.
    if (
        reply.keys() != _RESPONSE
        or type(reply["v"]) is not int
        or type(reply["revision"]) is not int
        or any(request[key] != reply[key] for key in ("v", "kind", "revision"))
        or reply["status"] not in ("propose", "clarify", "unsupported", "unavailable")
        or not isinstance(reply["message"], str)
        or len(reply["message"]) > 1200
        or type(reply["data"]) is not dict
    ):
        return _fallback(request)
    data = reply["data"]
    if reply["status"] != "propose":
        return reply if not data and reply["message"].strip() else _fallback(request)
    if request["kind"] == "story":
        from services.adventure.story import parse

        parse("preview", data["story"])
    if request["kind"] in ("action", "review"):
        offered = request["allowed"].get("effects", [])
        effects = data["effects"]
        if (
            not isinstance(effects, list)
            or len(effects) > len(offered)
            or any(
                type(effect) is not dict
                or effect.keys() != {"op", "target", "source"}
                or any(not isinstance(s, str) or not s for s in effect.values())
                or effect["op"] not in offered
                for effect in effects
            )
            or len({e["op"] for e in effects}) != len(effects)
        ):
            return _fallback(request)
    return reply


async def ask(
    request: Packet, *, generate: Generate, propose: Propose | None = None
) -> Packet:
    """Return a suggestion at the original revision or a non-mutating fallback."""
    called = False
    running: asyncio.Task[Any] | None = None
    fallback = _fallback(request if isinstance(request, dict) else {})

    async def once(prompt: Packet) -> Packet:
        nonlocal called, running
        if called:
            raise ValueError("One generation per request.")
        called = True
        _json(prompt, 32000)
        running = asyncio.current_task()
        try:
            raw = await generate(prompt)
            _json(raw, 64000)
            return raw
        finally:
            running = None

    try:
        frozen = _json(request, 16000)
        original = json.loads(frozen)
        _check(original)
        if propose is None:
            propose = import_module("services.adventure.imagination").propose
        reply = await asyncio.wait_for(
            propose(json.loads(frozen), generate=once), timeout=_TIMEOUT
        )
        return _checked(original, json.loads(_json(reply, 64000)))
    except Exception:  # noqa: BLE001 — no private prompt or provider error in logs
        return fallback
    finally:
        # A retained callback cannot start another attempt after a refusal or timeout.
        called = True
        if running is not None and running is not asyncio.current_task():
            cancel_other(running)
            await asyncio.gather(running, return_exceptions=True)


async def ask_in_game(
    request: Packet,
    *,
    adventure_id: int,
    guild_id: int,
    channel_id: int,
    player_id: int,
    permitted_and_consented: Callable[[], Awaitable[bool]],
) -> Packet:
    """Supervised action preview. Bind the callback to this member, text and channel.

    The caller supplies a public projection at Game.revision and must recheck
    authority again on confirmation. No payment, reward or turn is committed.
    The existing Adventure text allowance counts the attempt even on refusal.
    """
    from core.runtime.ai.redaction import redact_payload
    from services import adventure_service as service
    from services import ai_gateway as ai
    from services.adventure import config, library, modes

    task = ai.AITask.ADVENTURE_UNDERSTAND
    mode: ai.StoryMode | None = None
    generated = False

    if type(request) is not dict:
        return _fallback({})
    if any(
        type(n) is not int or n < 1
        for n in (adventure_id, guild_id, channel_id, player_id)
    ):
        return _fallback(request)

    async def current() -> service.Game:
        nonlocal mode
        if await permitted_and_consented() is not True:
            raise PermissionError
        game = await service.get(adventure_id)
        if (
            game is None
            or game.id != adventure_id
            or game.guild_id != guild_id
            or (game.thread_id or game.channel_id) != channel_id
            or game.status != service.ACTIVE
            or game.revision != request["revision"]
            or not game.can_go_on
            or game.player(player_id) is None
            or game.state is None
            or game.state.ending
            or not any(h.user_id == player_id for h in game.state.waiting_for)
            or game.deadline is None
            or game.deadline <= datetime.now(timezone.utc)
            or not await config.storyteller_is_on(guild_id, task)
            or not await library.is_here(guild_id, game.place_id, game.story_key)
        ):
            raise PermissionError
        now = await modes.story_mode(guild_id, game.place_id)
        if mode is not None and mode != now:
            raise PermissionError
        mode = now
        return game

    def public_json(packet: Packet, limit: int) -> str:
        # Moderation is a separate provider boundary outside gateway redaction.
        # Reject sensitive inputs entirely, including dynamic keys in model JSON.
        encoded = _json(packet, limit)
        if redact_payload(packet).replacements or redact_payload(encoded).replacements:
            raise PermissionError
        return encoded

    async def generate(prompt: Packet) -> Packet:
        nonlocal generated
        prompt = json.loads(public_json(prompt, 32000))
        if (
            prompt.keys()
            != {
                "v",
                "kind",
                "system",
                "input",
                "schema",
                "max_output_tokens",
                "timeout_seconds",
            }
            or type(prompt["v"]) is not int
            or prompt["v"] != 1
            or prompt["kind"] != "action"
            or not isinstance(prompt["system"], str)
            or not prompt["system"].strip()
            or not isinstance(prompt["input"], dict)
            or not isinstance(prompt["schema"], dict)
            or type(prompt["max_output_tokens"]) is not int
            or prompt["max_output_tokens"] < 1
            or type(prompt["timeout_seconds"]) not in (int, float)
            or prompt["timeout_seconds"] <= 0
        ):
            raise ValueError("Invalid action prompt.")
        payload = public_json(prompt["input"], 16000)
        game = await current()
        if not await service.take_ai_call(game):
            raise PermissionError
        await current()
        if not await ai.story_text_allowed(payload, mode):
            raise PermissionError
        await current()
        answer = await ai.execute(
            ai.AIRequest(
                context=ai.AIRequestContext(
                    task=task,
                    scope=ai.AIScope.USER,
                    guild_id=guild_id,
                    actor_id=player_id,
                    channel_id=channel_id,
                    source="adventure",
                ),
                # Only the trusted channel decides tone. The adapter supplies a
                # standard suffix when a projection has no mode.
                system_prompt=(
                    prompt["system"].removesuffix(
                        "\n\n" + modes.TONE[ai.StoryMode.STANDARD]
                    )
                    + "\n"
                    + modes.TONE[mode]
                ),
                payload=prompt["input"],
                response_schema=prompt["schema"],
                mode=ai.AIResponseMode.JSON,
                max_output_tokens=min(350, prompt["max_output_tokens"]),
                timeout_seconds=min(8.0, prompt["timeout_seconds"]),
            )
        )
        if answer.degraded or answer.task != task or answer.data is None:
            raise ValueError("No answer.")
        generated = True
        return answer.data

    try:
        request = json.loads(public_json(request, 16000))
        # Only the acting player may carry an explicit side. Derive it
        # for older, label-only projections. Never let a user choose enemy POV.
        actor = request["scene"].get("actor")
        acting = None
        if actor is not None:
            for entity in request["scene"]["entities"]:
                if entity.get("id") == actor:
                    acting = entity
                    if entity.pop("side", "party") != "party":
                        return _fallback(request)
        # For this supervised slice only the visible labels and effect IDs
        # can accompany a player's text. No private history or world state.
        if (
            request["kind"] == "action"
            and request["text"].strip()
            and not request["history"]
            and request["allowed"].keys() <= {"effects"}
            and request["scene"].keys() <= {"entities", "objects", "actor"}
            and (
                "actor" not in request["scene"]
                or request["scene"]["actor"]
                in {
                    e["id"]
                    for e in request["scene"]["entities"]
                    if e["id"] in {"player_1", "player_2", "player_3", "player_4"}
                }
            )
            and all(
                isinstance(group, list)
                and all(
                    record.keys() == {"id", "label"}
                    and all(isinstance(s, str) for s in record.values())
                    for record in group
                )
                for key, group in request["scene"].items()
                if key != "actor"
            )
        ):
            if acting is not None:
                acting["side"] = "party"
            reply = await ask(request, generate=generate)
            if not generated:
                return _fallback(request)
            await current()
            if await ai.story_text_allowed(public_json(reply, 8000), mode):
                await current()
                return reply
    except Exception:  # noqa: BLE001 — unreadable permission or policy means no preview
        pass
    return _fallback(request if isinstance(request, dict) else {})

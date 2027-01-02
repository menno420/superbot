"""Use real Adventure packets and parsers, replacing only I/O and policy sources."""

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from tools.game_sim.workshop import FARMER, GHOST, GUILD, pin

from services.adventure import workshop_ai as bridge
from services.adventure.encounter import Encounter
from services.adventure.workshop import Workshop

_STORY_CHECK = bridge.ai.story_text_allowed


@pytest.fixture
def io(monkeypatch):
    @asynccontextmanager
    async def transaction():
        yield "conn"

    calls = SimpleNamespace(
        enabled=AsyncMock(return_value=True),
        mode=AsyncMock(return_value=bridge.ai.StoryMode.GENTLE),
        limits=AsyncMock(
            return_value=bridge.limits.Limits(texts_per_adventure=4, texts_a_day=9)
        ),
        today=AsyncMock(return_value=True),
        check=AsyncMock(return_value=True),
        execute=AsyncMock(),
        reserve=AsyncMock(return_value=True),
        permitted=AsyncMock(return_value=True),
    )
    monkeypatch.setattr(bridge.config, "storyteller_is_on", calls.enabled)
    monkeypatch.setattr(bridge.modes, "story_mode", calls.mode)
    monkeypatch.setattr(bridge.limits, "of_guild", calls.limits)
    monkeypatch.setattr(bridge.db, "count_ai_call_today", calls.today)
    monkeypatch.setattr(bridge.pool, "transaction", transaction)
    monkeypatch.setattr(bridge.ai, "story_text_allowed", calls.check)
    monkeypatch.setattr(bridge.ai, "execute", calls.execute)
    return calls


def answer(**data):
    return SimpleNamespace(
        task=bridge.ai.AITask.ADVENTURE_UNDERSTAND, degraded=False, data=data
    )


def draft():
    book = Workshop(GUILD, 1)
    book.edit(GUILD, 1, 1, GHOST, seen=0, powers=("phase", "telekinesis"))
    return book


async def ask(io, packet, player=1):
    return await bridge.suggest(
        packet,
        guild_id=GUILD,
        channel_id=23,
        player_id=player,
        permitted_and_consented=io.permitted,
        reserve_action=io.reserve,
    )


@pytest.mark.parametrize(
    ("delays", "phase"), [([7, 7], ""), ([13], "request"), ([7, 13], "reply")]
)
async def test_deferred_moderation_is_bounded_and_fails_closed(
    io, monkeypatch, delays, phase
):
    """Simulate a cold first connection without sleeping or calling an SDK."""
    from core.runtime.ai import gateway

    checks = AsyncMock(return_value=True)
    waits = []
    elapsed = iter([7, *delays])

    async def simulate(check, timeout):
        waits.append(timeout)
        if next(elapsed) > timeout:
            check.close()
            raise asyncio.TimeoutError
        return await check

    real = gateway.AIGateway(providers={"offline": object()})
    monkeypatch.setattr(
        gateway,
        "asyncio",
        SimpleNamespace(wait_for=simulate, TimeoutError=asyncio.TimeoutError),
    )
    monkeypatch.setattr(
        gateway, "default_moderator", lambda: SimpleNamespace(story_allowed=checks)
    )
    monkeypatch.setattr(bridge.ai, "get_default_gateway", lambda: real)
    monkeypatch.setattr(bridge.ai, "story_text_allowed", _STORY_CHECK)
    # A stock story retains its five-second, fail-closed deadline.
    assert not await bridge.ai.story_text_allowed("A stock story.")
    io.execute.return_value = answer(
        reply="The bell links you to iron.",
        question="Can anyone silence it?",
        changes=[],
        ready=False,
    )
    packet = draft().request(GUILD, 1, 1, "interview", "Can I lift a bronze bell?")
    reply = await ask(io, packet)
    assert waits == [5, *([12] * len(delays))]
    assert checks.call_count == len(waits)
    io.today.assert_awaited_once()
    if phase == "request":
        io.execute.assert_not_awaited()
    else:
        io.execute.assert_awaited_once()
    if phase:
        assert reply["status"] == "unavailable"
        assert f"timed out on the {phase}" in reply["message"]
        assert "iron" not in str(reply)
        assert not reply["data"]
    else:
        assert reply["status"] == "clarify"


async def test_discuss_then_review_complete_build(io):
    book = draft()
    request = book.request(GUILD, 1, 1, "interview", "I pull iron by ringing my bell.")
    io.execute.return_value = answer(
        reply="The bell links you to iron.",
        question="Can anyone silence it?",
        changes=[],
        ready=False,
    )
    reply = await ask(io, request)
    assert reply["status"] == "clarify"
    assert book.interview(GUILD, 1, 1, request, reply) == GHOST
    request = book.request(GUILD, 1, 1, "review", "A cloth muffles it.")
    io.execute.return_value = answer(
        verdict="accept",
        summary="You need the bell.",
        reasons=["The ringing can stop."],
        costs_cancelled="",
        loopholes="",
        synergies="",
        party_questions=[],
        unmodelled=["Flight"],
        effects=[
            dict(op=op, target="self", source="innate")
            for op in ("phase", "telekinesis")
        ],
    )
    reply = await ask(io, request)
    book.review(GUILD, 1, 1, request, reply)
    assert any("Flight" in line for line in reply["data"]["reasons"])
    assert book.confirm(GUILD, 1, 1, seen=request["revision"]).powers == (
        "phase",
        "telekinesis",
    )
    assert io.today.await_count == 2
    assert io.check.await_count == 4
    io.reserve.assert_not_awaited()
    io.today.assert_awaited_with(GUILD, 9, conn="conn")
    io.mode.assert_awaited_with(GUILD, 23)
    sent = io.execute.await_args.args[0]
    assert sent.context.actor_id == 1
    assert sent.context.channel_id == 23
    assert sent.context.guild_id == GUILD
    assert sent.context.task == bridge._TASK
    assert sent.payload["draft"]["allocation"]["might"] == 100
    assert "silence" in sent.payload["history"][-1]
    assert sent.max_output_tokens == 1200
    assert sent.response_schema["strict"]
    assert sent.system_prompt.endswith(bridge.modes.TONE[bridge.ai.StoryMode.GENTLE])


@pytest.mark.parametrize(
    ("op", "source", "intent"),
    [
        ("vent", "valve", "I open the pressure tap to bleed off the boiler."),
        ("immobilize", "chain", "I lash a chain around the wheel and brake."),
        ("distract", "player_1", "I mimic the station master's whistle."),
        ("escape", "exit", "We slip out through the exit."),
    ],
)
async def test_action_preview_and_confirm(io, op, source, intent):
    game = Encounter(GUILD, (await pin(1, FARMER, ()), await pin(2, GHOST, ("phase",))))
    request = game.request(GUILD, 1, intent)
    io.execute.return_value = answer(
        outcome="propose",
        intent=intent,
        say="",
        question="",
        effects=[
            dict(op=op, target="party" if op == "escape" else "engine", source=source)
        ],
    )
    reply = await ask(io, request | {"history": ["private note"]})
    ticket = game.suggest(GUILD, 1, request, reply)
    assert ticket.plan.op == op
    assert game.revision == 0
    game.confirm(GUILD, 1, ticket)
    assert game.revision == 1
    io.reserve.assert_awaited_once_with(4)
    io.today.assert_awaited_once_with(GUILD, 9, conn="conn")
    sent = io.execute.await_args.args[0]
    assert sent.max_output_tokens == 400
    assert not sent.payload["history"]
    assert "Wisp" not in str(sent.payload)
    assert "private note" not in str(io.check.await_args_list)


@pytest.mark.parametrize(
    "fault",
    [
        "off",
        "consent",
        "quota",
        "screen",
        "output",
        "mode",
        "timeout",
        "late",
        "malformed",
        "secret",
        "hidden",
        "empty",
    ],
)
async def test_fails_closed(io, fault):
    packet = draft().request(GUILD, 1, 1, "interview", "My idea")
    io.execute.return_value = answer(
        reply="A private reply.", question="How?", changes=[], ready=False
    )
    if fault == "off":
        io.enabled.return_value = False
    if fault == "consent":
        io.permitted.return_value = False
    if fault == "quota":
        io.today.return_value = False
    if fault == "screen":
        io.check.return_value = False
    if fault == "output":
        io.check.side_effect = [True, False]
    if fault == "mode":
        io.mode.side_effect = [bridge.ai.StoryMode.GENTLE, bridge.ai.StoryMode.OPEN]
    if fault == "timeout":
        io.execute.side_effect = asyncio.TimeoutError
    if fault == "late":
        io.permitted.side_effect = [True, True, True, True, False]
    if fault == "malformed":
        io.execute.return_value.data["patch"] = dict(stats=999)
    if fault == "secret":
        packet["text"] = "sk-" + "a" * 50
    if fault == "hidden":
        packet["draft"]["other_owner"] = "Private"
    if fault == "empty":
        packet["text"] = ""
    result = await ask(io, packet)
    assert result["status"] == "unavailable"
    assert not result["data"]
    assert "private reply" not in str(result)
    if fault in {"screen", "output"}:
        assert "didn't clear" in result["message"]
    if fault in {"off", "consent", "secret", "hidden", "empty"}:
        io.today.assert_not_awaited()
    if fault not in {"output", "timeout", "late", "malformed"}:
        io.execute.assert_not_awaited()
    else:
        io.execute.assert_awaited_once()


async def test_scene_projection_and_encounter_quota(io):
    game = Encounter(GUILD, (await pin(1, FARMER, ()), await pin(2, GHOST, ())))
    request = game.request(GUILD, 1, "I cry fire!")
    request["scene"]["entities"][0]["hidden"] = "Secret tactic"
    assert (await ask(io, request))["status"] == "unavailable"
    io.reserve.assert_not_awaited()
    io.reserve.return_value = False
    request = game.request(GUILD, 1, "I cry fire!")
    assert (await ask(io, request))["status"] == "unavailable"
    io.reserve.assert_awaited_once_with(4)
    io.today.assert_not_awaited()
    io.execute.assert_not_awaited()
    io.check.assert_not_awaited()


@pytest.mark.parametrize("enabled", [True, False])
async def test_real_gateway_obeys_guild_model_and_switch_without_network(
    io, monkeypatch, enabled
):
    from utils.db import ai as ai_db

    monkeypatch.setenv("AI_ENABLED", "1")
    monkeypatch.setattr(
        ai_db,
        "get_guild_policy",
        AsyncMock(
            return_value={
                "enabled": enabled,
                "default_provider": "anthropic",
                "default_model": "claude-haiku-5-5",
            }
        ),
    )
    fake = SimpleNamespace(
        name="anthropic",
        execute=AsyncMock(
            return_value='{"reply":"A bell binds you.","question":"Who can silence it?","changes":[],"ready":false}'
        ),
    )
    gateway = bridge.ai.AIGateway(providers={"anthropic": fake})
    monkeypatch.setattr(bridge.ai, "execute", gateway.execute)
    packet = draft().request(GUILD, 1, 1, "interview", "Can I move a bronze door?")
    reply = await ask(io, packet)
    if enabled:
        fake.execute.assert_awaited_once()
        assert fake.execute.await_args.kwargs["model"] == "claude-haiku-5-5"
        assert reply["status"] == "clarify"
        assert "Who can silence" in reply["message"]
    else:
        fake.execute.assert_not_awaited()
        assert reply["status"] == "unavailable"


async def test_teammate_distraction_reaches_the_model_without_history(io, monkeypatch):
    deadlines = []

    async def record_deadline(call, timeout):
        deadlines.append(timeout)
        return await call

    monkeypatch.setattr(
        bridge.imagination,
        "asyncio",
        SimpleNamespace(wait_for=record_deadline, TimeoutError=asyncio.TimeoutError),
    )
    seats = (await pin(1, FARMER, ()), await pin(2, GHOST, ("phase", "telekinesis")))
    game = Encounter(GUILD, seats, seed=0)
    game.confirm(GUILD, 1, game.quick(GUILD, 1, "distract"))
    text = "While it is distracted I bind the drive wheel to the emergency brake."
    request = game.request(GUILD, 2, text)
    io.execute.return_value = answer(
        outcome="propose",
        intent=text,
        say="",
        question="",
        effects=[dict(op="immobilize", target="engine", source="chain")],
    )
    reply = await ask(io, request, player=2)
    sent = io.execute.await_args.args[0]
    assert deadlines == [24]
    assert sent.timeout_seconds == 10
    assert sent.payload["scene"]["entities"][0]["conditions"] == ["distracted"]
    assert not sent.payload["history"]
    ticket = game.suggest(GUILD, 2, request, reply)
    assert "P1 distraction +4" in ticket.summary
    game.confirm(GUILD, 2, ticket)
    next_request = game.request(GUILD, 1, "Run for the exit.")
    assert "distracted" not in next_request["scene"]["entities"][0]["conditions"]
    next_request["scene"]["entities"][0]["conditions"] = ["private tactics"]
    await ask(io, next_request)
    assert io.execute.await_count == 1

"""Adapter failures and supervised policies, all I/O replaced with fakes."""

import asyncio
import copy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services import adventure_service as service
from services import ai_gateway as ai
from services.adventure import config, library, modes, proposal, rules
from services.adventure.story import stories

ACTION = dict(
    v=1,
    kind="action",
    revision=3,
    text="I bind the drive wheel.",
    scene={
        "entities": [{"id": "engine", "label": "Ticket Engine"}],
        "objects": [{"id": "chain", "label": "Chain"}],
    },
    draft={},
    allowed={"effects": ["immobilize"]},
    history=[],
)
EFFECT = {"op": "immobilize", "target": "engine", "source": "chain"}
REPLY = dict(
    v=1,
    kind="action",
    revision=3,
    status="propose",
    message="Fasten the chain?",
    data={"effects": [EFFECT], "intent": "Bind"},
)


async def fake(request, *, generate):
    return await generate(
        dict(
            v=1,
            kind=request["kind"],
            system="Suggest one action.",
            input=request,
            schema={"name": "action", "strict": True, "schema": {"type": "object"}},
            max_output_tokens=900,
            timeout_seconds=18,
        )
    )


@pytest.mark.parametrize(
    "change",
    [
        {"v": True},
        {"revision": -1},
        {"revision": True},
        {"draft": {"bio": "private"}},
        {"text": "a" * 201},
        {"history": ["a"] * 9},
        {"kind": "unknown"},
        {"unexpected": "name"},
        {"scene": {"entities": [float("nan")]}},
        {"scene": {"hidden": "x" * 17000}},
    ],
)
async def test_bad_request_never_reaches_generator(change):
    generate = AsyncMock()
    reply = await proposal.ask(ACTION | change, generate=generate, propose=fake)
    assert reply["status"] == "unavailable"
    assert reply["data"] == {}
    generate.assert_not_awaited()


@pytest.mark.parametrize(
    "change",
    [
        {"v": 1.0},
        {"revision": 4},
        {"revision": 3.0},
        {"kind": "story"},
        {"status": "clarify"},
        {"status": "commit"},
        {"data": {"effects": [EFFECT, EFFECT]}},
        {"data": {"effects": [EFFECT | {"op": "wish"}]}},
        {"data": {"effects": [EFFECT | {"source": 123}]}},
        {"data": {"effects": [EFFECT | {"cost": -1}]}},
    ],
)
async def test_reject_stale_malformed_or_unauthorized(change):
    reply = await proposal.ask(
        ACTION, generate=AsyncMock(return_value=REPLY | change), propose=fake
    )
    assert reply["revision"] == 3
    assert reply["status"] == "unavailable"
    assert not reply["data"]


async def test_only_one_attempt_and_no_input_aliases():
    async def retries(request, *, generate):
        request["scene"].clear()
        await generate(request)
        return await generate(request)

    generate = AsyncMock(return_value=REPLY)
    before = copy.deepcopy(ACTION)
    reply = await proposal.ask(ACTION, generate=generate, propose=retries)
    assert before == ACTION
    assert reply["status"] == "unavailable"
    generate.assert_awaited_once()


async def test_missing_partner_and_timeout(monkeypatch):
    def missing(_name):
        raise ImportError("private detail")

    monkeypatch.setattr(proposal, "import_module", missing)
    generate = AsyncMock()
    reply = await proposal.ask(ACTION, generate=generate)
    assert reply["status"] == "unavailable"
    assert "detail" not in str(reply)
    generate.assert_not_awaited()

    monkeypatch.setattr(proposal, "_TIMEOUT", 0.01)

    async def slow(_prompt):
        await asyncio.sleep(10)

    assert await proposal.ask(ACTION, generate=slow, propose=fake) == reply


async def test_story_uses_the_canonical_validator():
    request = ACTION | {"kind": "story"}
    invalid = REPLY | {"kind": "story", "data": {"story": {"start": "void"}}}
    reply = await proposal.ask(
        request, generate=AsyncMock(return_value=invalid), propose=fake
    )
    assert reply["status"] == "unavailable"


@pytest.fixture
def gateway(monkeypatch):
    game = service.Game(
        1,
        2,
        3,
        4,
        "aethermoor",
        2,
        "live",
        service.ACTIVE,
        3,
        3,
        players=[service.Player(4, "mage")],
        thread_id=5,
        mode_channel_id=6,
        deadline=datetime.now(timezone.utc) + timedelta(minutes=3),
        state=rules.begin(stories()["aethermoor"], 2, [(4, "mage")]),
    )
    result = SimpleNamespace(game=game, consent=AsyncMock(return_value=True))
    for module, key, value in [
        (service, "get", game),
        (service, "take_ai_call", True),
        (library, "is_here", True),
        (config, "storyteller_is_on", True),
        (modes, "story_mode", ai.StoryMode.STANDARD),
        (ai, "story_text_allowed", True),
        (
            ai,
            "execute",
            ai.AIResponse(
                ai.AITask.ADVENTURE_UNDERSTAND, "fake", "offline", data=REPLY
            ),
        ),
    ]:
        mock = AsyncMock(return_value=value)
        monkeypatch.setattr(module, key, mock)
        setattr(result, key, mock)
    monkeypatch.setattr(
        proposal, "import_module", lambda _name: SimpleNamespace(propose=fake)
    )
    return result


async def run(gateway, **changes):
    args = dict(
        adventure_id=1,
        guild_id=2,
        player_id=4,
        channel_id=5,
        permitted_and_consented=gateway.consent,
    )
    return await proposal.ask_in_game(ACTION, **(args | changes))


async def test_metered_once_and_checked_again_before_showing(gateway):
    assert await run(gateway) == REPLY
    gateway.take_ai_call.assert_awaited_once_with(gateway.game)
    gateway.execute.assert_awaited_once()
    request = gateway.execute.await_args.args[0]
    assert request.context.task == ai.AITask.ADVENTURE_UNDERSTAND
    assert request.context.guild_id == 2
    assert request.context.actor_id == 4
    assert request.context.channel_id == 5
    assert request.payload == ACTION
    assert (
        request.system_prompt
        == "Suggest one action.\n" + modes.TONE[ai.StoryMode.STANDARD]
    )
    assert request.response_schema == {
        "name": "action",
        "strict": True,
        "schema": {"type": "object"},
    }
    assert request.max_output_tokens == 350
    assert request.timeout_seconds == 8
    assert request.tools == ()
    assert not gateway.game.state.choices
    assert gateway.story_text_allowed.await_count == 2
    gateway.story_mode.assert_awaited_with(2, 6)


@pytest.mark.parametrize(
    "changes", [{"guild_id": 7}, {"player_id": 9}, {"channel_id": 3}]
)
async def test_no_cross_scope_calls(gateway, changes):
    assert (await run(gateway, **changes))["status"] == "unavailable"
    gateway.execute.assert_not_awaited()
    gateway.take_ai_call.assert_not_awaited()


@pytest.mark.parametrize(
    "gate",
    ["consent", "storyteller_is_on", "is_here", "take_ai_call", "story_text_allowed"],
)
async def test_gate_failure(gateway, gate):
    getattr(gateway, gate).return_value = False
    assert (await run(gateway))["status"] == "unavailable"
    gateway.execute.assert_not_awaited()
    if gate != "story_text_allowed":
        gateway.story_text_allowed.assert_not_awaited()


@pytest.mark.parametrize(
    "gate", ["consent", "story_mode", "story_text_allowed", "revision"]
)
async def test_discard_when_something_changed(gateway, gate):
    if gate == "revision":

        async def change(_request):
            gateway.game.revision += 1
            return ai.AIResponse(
                ai.AITask.ADVENTURE_UNDERSTAND, "fake", "offline", data=REPLY
            )

        gateway.execute.side_effect = change
    elif gate == "story_mode":
        gateway.story_mode.side_effect = [ai.StoryMode.STANDARD] * 3 + [
            ai.StoryMode.GENTLE
        ]
    elif gate == "consent":
        gateway.consent.side_effect = [True, True, True, False]
    else:
        gateway.story_text_allowed.side_effect = [True, False]
    assert (await run(gateway))["status"] == "unavailable"
    gateway.execute.assert_awaited_once()


@pytest.mark.parametrize(
    "changes",
    [
        {"history": ["private"]},
        {"scene": {"enemy_plan": "wait"}},
        {"scene": {"objects": [{"id": "chain", "label": "Chain", "bio": "secret"}]}},
        {"allowed": {"effects": ["immobilize"], "other": "secret"}},
    ],
)
async def test_supervised_route_excludes_nonpublic_context(gateway, changes):
    reply = await proposal.ask_in_game(
        ACTION | changes,
        adventure_id=1,
        guild_id=2,
        player_id=4,
        channel_id=5,
        permitted_and_consented=gateway.consent,
    )
    assert reply["status"] == "unavailable"
    gateway.get.assert_not_awaited()
    gateway.execute.assert_not_awaited()


async def test_degraded_gateway_response_never_reaches_preview(gateway):
    gateway.execute.return_value = ai.AIResponse(
        ai.AITask.ADVENTURE_UNDERSTAND, "fake", "offline", data=REPLY, degraded=True
    )
    assert (await run(gateway))["status"] == "unavailable"
    gateway.take_ai_call.assert_awaited_once()
    gateway.execute.assert_awaited_once()


@pytest.mark.parametrize(
    "private",
    [
        "user@example.org",
        "123456789012345678",
        "https://cdn.discordapp.com/attachments/123/file",
    ],
)
async def test_sensitive_input_never_reaches_moderation_or_generation(gateway, private):
    reply = await proposal.ask_in_game(
        ACTION | {"text": private},
        adventure_id=1,
        guild_id=2,
        player_id=4,
        channel_id=5,
        permitted_and_consented=gateway.consent,
    )
    assert reply["status"] == "unavailable"
    gateway.story_text_allowed.assert_not_awaited()
    gateway.take_ai_call.assert_not_awaited()
    gateway.execute.assert_not_awaited()


async def test_sensitive_reply_never_reaches_moderation_or_player(gateway):
    gateway.execute.return_value = ai.AIResponse(
        ai.AITask.ADVENTURE_UNDERSTAND,
        "fake",
        "offline",
        data=REPLY | {"message": "user@example.org"},
    )
    reply = await run(gateway)
    assert reply["status"] == "unavailable"
    assert "user@example.org" not in str(reply)
    gateway.story_text_allowed.assert_awaited_once()
    assert "user@example.org" not in str(gateway.story_text_allowed.await_args)


@pytest.mark.parametrize("reason", ["player", "story"])
async def test_no_spend_for_lost_seat_or_unreadable_story(gateway, reason):
    if reason == "player":
        gateway.game.players.clear()
    else:
        gateway.game.state.scene = "missing"
    assert (await run(gateway))["status"] == "unavailable"
    gateway.take_ai_call.assert_not_awaited()
    gateway.story_text_allowed.assert_not_awaited()


@pytest.mark.parametrize(
    "change",
    [
        {"kind": "review"},
        {"timeout_seconds": True},
        {"max_output_tokens": -1},
        {"system": "user@example.org"},
        {"model": "other"},
    ],
)
async def test_malformed_or_private_partner_prompt_never_dispatched(
    gateway, monkeypatch, change
):
    async def malformed(request, *, generate):
        async def changed(prompt):
            return await generate(prompt | change)

        return await fake(request, generate=changed)

    monkeypatch.setattr(
        proposal, "import_module", lambda _name: SimpleNamespace(propose=malformed)
    )
    assert (await run(gateway))["status"] == "unavailable"
    gateway.take_ai_call.assert_not_awaited()
    gateway.story_text_allowed.assert_not_awaited()
    gateway.execute.assert_not_awaited()


async def test_revoke_during_reservation(gateway):
    gateway.consent.side_effect = [True, False]
    assert (await run(gateway))["status"] == "unavailable"
    gateway.story_text_allowed.assert_not_awaited()
    gateway.execute.assert_not_awaited()


async def test_retained_callback_cannot_begin_generation_after_return():
    callbacks = []

    async def defer(request, *, generate):
        callbacks.append(generate)
        return REPLY | dict(status="clarify", message="Which wheel?", data={})

    provider = AsyncMock()
    reply = await proposal.ask(ACTION, generate=provider, propose=defer)
    assert reply["status"] == "clarify"
    with pytest.raises(ValueError):
        await callbacks[0](ACTION)
    provider.assert_not_awaited()


async def test_combined_gateway_with_real_prompt_and_fake_provider(
    gateway, monkeypatch
):
    gateway.story_mode.return_value = ai.StoryMode.GENTLE
    partner = pytest.importorskip("services.adventure.imagination")
    monkeypatch.setattr(proposal, "import_module", lambda _: partner)
    gateway.execute.return_value = ai.AIResponse(
        ai.AITask.ADVENTURE_UNDERSTAND,
        "fake",
        "offline",
        data=dict(
            outcome="propose",
            intent="Block the wheel",
            say="Use the chain.",
            question="",
            effects=[EFFECT],
        ),
    )
    request = copy.deepcopy(ACTION)
    request["scene"]["actor"] = "player_1"
    request["scene"]["entities"].append(dict(id="player_1", label="Acting player"))
    reply = await proposal.ask_in_game(
        request,
        adventure_id=1,
        guild_id=2,
        player_id=4,
        channel_id=5,
        permitted_and_consented=gateway.consent,
    )
    assert reply["status"] == "propose"
    assert reply["data"]["effects"] == [EFFECT]
    system = gateway.execute.await_args.args[0].system_prompt
    assert system.count(modes.TONE[ai.StoryMode.GENTLE]) == 1
    assert modes.TONE[ai.StoryMode.STANDARD] not in system
    gateway.take_ai_call.assert_awaited_once()
    gateway.execute.assert_awaited_once()
    assert gateway.story_text_allowed.await_count == 2


async def test_unfinished_callback_cancelled_when_proposal_ends():
    started = asyncio.Event()
    work = []

    async def slow(prompt):
        started.set()
        await asyncio.Event().wait()

    async def detach(request, *, generate):
        work.append(asyncio.create_task(generate(request)))
        await started.wait()
        return REPLY | dict(status="clarify", message="What happened?", data={})

    reply = await proposal.ask(ACTION, generate=slow, propose=detach)
    assert reply["status"] == "clarify"
    assert work[0].cancelled()


async def test_user_cannot_choose_enemy_perspective(gateway):
    scene = dict(
        actor="player_1",
        entities=[dict(id="player_1", label="Acting player", side="enemy")],
    )
    result = await proposal.ask_in_game(
        ACTION | dict(scene=scene),
        adventure_id=1,
        guild_id=2,
        player_id=4,
        channel_id=5,
        permitted_and_consented=gateway.consent,
    )
    assert result["status"] == "unavailable"
    gateway.take_ai_call.assert_not_awaited()


async def test_combined_overload_review():
    partner = pytest.importorskip("services.adventure.imagination")
    from services.adventure.workshop import Workshop
    from tools.game_sim.workshop import GHOST

    ws = Workshop(1, 2)
    ws.edit(1, 2, 1, GHOST, seen=0, powers=("overload",))
    request = ws.request(1, 2, 1, "review", "Power consumes the core.")
    model = dict(
        verdict="accept",
        summary="A limited surge.",
        costs_cancelled="",
        loopholes="",
        synergies="",
        reasons=["The core depletes."],
        effects=[dict(op="overload", target="self", source="innate")],
        unmodelled=[],
        party_questions=[],
    )
    reply = await proposal.ask(
        request, generate=AsyncMock(return_value=model), propose=partner.propose
    )
    assert ws.review(1, 2, 1, request, reply) == ("overload",)

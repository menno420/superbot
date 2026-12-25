"""What a player types becomes one of their choices, or nothing happens."""

import asyncio
import copy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core.runtime.ai.contracts import AIResponse, AITask
from services import adventure_service as service
from services.adventure import listener, rules
from services.adventure.rules import RuleError
from services.adventure.state import Trained
from services.adventure.story import stories

ANN = 111_111_111_111_111_111
TALE = stories()["aethermoor"]


def game(*, fight=False, moves=()):
    state = rules.begin(TALE, 2, [(ANN, "warrior")], {ANN: Trained(moves=moves)})
    if fight:
        state.scene = next(key for key, scene in TALE.scenes.items() if scene.fight)
        rules._enter(TALE, state)
    return SimpleNamespace(id=7, guild_id=10, story=TALE, state=state, status=service.ACTIVE)


@pytest.fixture
def ai(monkeypatch):
    state = SimpleNamespace(
        on=AsyncMock(return_value=True), take=AsyncMock(return_value=True), execute=AsyncMock(),
    )
    state.says = lambda key: setattr(
        state.execute, "return_value",
        AIResponse(AITask.ADVENTURE_UNDERSTAND, "openai", "m", data={"choice": key}),
    )
    monkeypatch.setattr(listener, "storyteller_is_on", state.on)
    monkeypatch.setattr(service, "take_ai_call", state.take)
    monkeypatch.setattr(listener.ai_gateway, "execute", state.execute)
    return state


async def test_it_offers_only_what_the_buttons_offer_and_changes_nothing(ai):
    now = game()
    before = copy.deepcopy(now.state)
    keys = [option.key for option in rules.options(TALE, now.state)]
    ai.says(keys[0])
    found = await listener.understand(now, ANN, "  I follow\n the tracks ")
    assert found.key == keys[0] and now.state == before
    request = ai.execute.await_args.args[0]
    assert request.payload["typed"] == "I follow the tracks"
    assert [c["key"] for c in request.payload["choices"]] == keys
    schema = request.response_schema["schema"]["properties"]["choice"]["enum"]
    assert schema == [*keys, "none"]
    assert "I follow" not in request.system_prompt
    assert str(ANN) not in str(request)


@pytest.mark.parametrize("answer", ["none", "ending", "", None, 5, ["track"]])
async def test_anything_else_is_not_understood(ai, answer):
    ai.says(answer)
    assert await listener.understand(game(), ANN, "I win at once") is None


@pytest.mark.parametrize("why", ["error", "slow", "empty", "stranger"])
async def test_without_an_answer_there_are_the_buttons(ai, why, monkeypatch):
    ai.says("track")
    if why == "error":
        ai.execute.side_effect = RuntimeError("down")
    elif why == "slow":
        monkeypatch.setattr(listener, "_LATEST", 0.01)

        async def slowly(_request):
            await asyncio.sleep(5)

        ai.execute.side_effect = slowly
    typed = "  " if why == "empty" else "I follow the tracks"
    who = 5 if why == "stranger" else ANN
    assert await listener.understand(game(), who, typed) is None
    if why not in ("error", "slow"):
        ai.execute.assert_not_awaited()


async def test_a_fight_knows_learned_moves_and_says_when_one_rests(ai):
    now = game(fight=True, moves=("poison_blade",))
    hero = now.state.heroes[0]
    keys = [c.key for c in listener.choices(TALE, now.state, hero)]
    assert keys == ["attack", "defend", "trick", "special", "poison_blade"]
    ai.says("poison_blade")
    assert (await listener.understand(now, ANN, "venom on my knife")).label == "Poison blade"
    hero.rest = 2
    with pytest.raises(RuleError, match="ready again in 2 rounds"):
        await listener.understand(now, ANN, "venom on my knife")


async def test_the_box_is_only_there_when_it_works(ai):
    now = game()
    assert await listener.is_on(now)
    ai.on.side_effect = RuntimeError("database away")
    assert not await listener.is_on(now)
    now.status = service.PAUSED
    assert not await listener.is_on(now)


@pytest.mark.parametrize("why,words", [("off", "is off now"), ("limit", "as much as it can")])
async def test_an_ai_that_does_not_listen_is_not_a_misunderstanding(ai, why, words):
    # "Say it in another way" sent people round in circles at the limit.
    (ai.on if why == "off" else ai.take).return_value = False
    with pytest.raises(service.AdventureError, match=words):
        await listener.understand(game(), ANN, "I follow the tracks")
    ai.execute.assert_not_awaited()

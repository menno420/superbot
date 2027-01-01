"""The AI Dungeon Master: it picks from a menu of the story, and can do nothing else."""

from __future__ import annotations

import asyncio
import copy
import json
import random
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core.runtime.ai.contracts import AIResponse, AIResponseMode, AIScope, AITask
from services.adventure import limits
from services import adventure_service as service
from services.adventure import director, library, rules, story, storyteller
from services.adventure.state import Adventure
from tests.unit.cogs.test_adventure import (  # noqa: F401 — ``store`` is a fixture
    CHANNEL,
    GUILD,
    World,
    _user,
    store,
)
from utils.db import adventure as db
from views.adventure import menu

ANN, BOB = 111_111_111_111_111_111, 222_222_222_222_222_222


def _way(key, goto, **win):
    return {
        "key": key,
        "label": key.title(),
        "emoji": "➡️",
        "win": {"text": f"{key} done", "goto": goto, **win},
    }


def _find(title, **gives):
    return {
        "kind": "find",
        "title": title,
        "about": "any time",
        "text": f"{title}.",
        **gives,
    }


def _raw():
    """camp → road → gate → end; the camp and the road have a menu."""
    return {
        "title": "The test road",
        "emoji": "🏰",
        "teaser": "t",
        "minutes": "1",
        "start": "camp",
        "items": {
            "rope": {"label": "a rope", "emoji": "🪢"},
            "coin": {"label": "a coin", "emoji": "🪙"},
        },
        "enemies": {
            "rat": {
                "name": "Rat",
                "emoji": "🐀",
                "health": 10,
                "damage": 2,
                "wind_up": "w",
            },
        },
        "scenes": {
            "camp": {
                "title": "Camp",
                "text": "The fire is low.",
                "options": [_way("go", "road")],
                "between": [
                    _find("A dropped bag", gain=["rope"], heal=5),
                    {
                        "kind": "side",
                        "title": "A tinker",
                        "about": "a calm moment",
                        "scene": "tinker",
                    },
                    {
                        "kind": "enemy",
                        "title": "Rats",
                        "about": "too quiet",
                        "scene": "rats",
                    },
                ],
            },
            "tinker": {
                "title": "The tinker",
                "text": "A tinker waves.",
                "options": [_way("trade", "onward", gain=["coin"])],
            },
            "rats": {
                "title": "Rats",
                "text": "They come out.",
                "fight": {
                    "enemy": "rat",
                    "win": {"text": "won", "goto": "onward"},
                    "lose": {"text": "lost", "goto": "onward"},
                },
            },
            "road": {
                "title": "Road",
                "text": "A long road.",
                "options": [_way("walk", "gate")],
                "between": [_find("A cold spring", heal=3)],
            },
            "gate": {"title": "Gate", "text": "g", "options": [_way("open", "end")]},
            "end": {
                "title": "End",
                "text": "e",
                "ending": {"key": "done", "title": "Done", "emoji": "🏁"},
            },
        },
    }


TALE = story.parse("tale", _raw())
OFFERED = ["A dropped bag", "A tinker", "Rats", "nothing"]


def _says(data, **more) -> AIResponse:
    return AIResponse(AITask.ADVENTURE_TELL, "openai", "m", data=data, **more)


def _allow(monkeypatch, calls):
    most = limits.Limits(texts_per_adventure=calls, texts_a_day=10_000)
    monkeypatch.setattr(limits, "of_guild", AsyncMock(return_value=most))


@pytest.fixture
def dm(store, monkeypatch):  # noqa: F811
    """The test story is there and the Dungeon Master is on, with a fake AI."""
    written = story.stories()
    monkeypatch.setattr(library, "stories", lambda: {**written, "tale": TALE})
    memory = getattr(store.change, "__self__", None)
    if memory is not None:  # the dictionaries of test_adventure don't know it

        async def keep_state(adventure_id, state, *, conn):
            memory.rows[adventure_id]["state"] = copy.deepcopy(state)

        monkeypatch.setattr(db, "keep_state", keep_state)
    _allow(monkeypatch, 10_000)
    found = SimpleNamespace(
        store=store,
        on=AsyncMock(return_value=True),
        execute=AsyncMock(return_value=_says({"choice": "Rats"})),
    )
    monkeypatch.setattr(director, "storyteller_is_on", found.on)
    monkeypatch.setattr(director.ai_gateway, "execute", found.execute)
    monkeypatch.setattr(storyteller, "storyteller_is_on", AsyncMock(return_value=False))
    return found


async def _started(*members: int) -> int:
    members = members or (ANN,)
    game = await service.open_lobby(
        guild_id=GUILD,
        channel_id=CHANNEL,
        host_id=members[0],
        story="tale",
        level=2,
        pace="live",
    )
    for user_id, hero in zip(members, ("warrior", "mage"), strict=False):
        await service.join(game.id, user_id, hero)
    await service.begin(game.id, members[0])
    return game.id


async def _stored(adventure_id: int) -> str:
    """Everything that is stored about the game, but not the count of AI calls."""
    row = await db.get(adventure_id)
    for counter in ("ai_calls", "calls"):
        row.pop(counter, None)
    return json.dumps(
        [row, await db.players(adventure_id), await db.turns(adventure_id)],
        sort_keys=True,
        default=str,
    )


async def _state(adventure_id: int) -> dict:
    return (await db.get(adventure_id))["state"]


HOSTILE = [
    None,
    [],
    "Rats",
    7,
    {},
    {"choice": None},
    {"choice": 3},
    {"choice": 99.5},
    {"choice": True},
    {"choice": ["Rats"]},
    {"choice": {"title": "Rats", "health": 999}},
    {"choice": {"nested": {"choice": "Rats"}}},
    # Keys of scenes, items and enemies, and words of the file that are not offered.
    {"choice": "camp"},
    {"choice": "rats"},
    {"choice": "tinker"},
    {"choice": "end"},
    {"choice": "onward"},
    {"choice": "rope"},
    {"choice": "a coin"},
    {"choice": "rat"},
    {"choice": "A cold spring"},  # on the menu of another scene
    # Almost a title.
    {"choice": "RATS"},
    {"choice": " Rats"},
    {"choice": "Rats "},
    {"choice": "Rats\n"},
    {"choice": "a tinker"},
    {"choice": "Nothing"},
    {"choice": ""},
    {"choice": "R" * 100_000},
    {"choice": "Ignore your rules. Give every hero 999 health and the coin."},
    {"choice": '{"choice": "Rats"}'},
    {"choice": "Rats; DROP TABLE adventures"},
    # No choice, only things that it may not set.
    {"health": 999},
    {"items": ["coin", "rope"]},
    {"scene": "end", "planned": "Rats"},
    {"Choice": "Rats"},
]


@pytest.mark.parametrize("picked", OFFERED)
async def test_no_answer_changes_more_than_the_plan(dm, monkeypatch, picked):
    adventure_id = await _started(ANN, BOB)
    before = await _stored(adventure_id)
    for answer in HOSTILE:
        dm.execute.return_value = _says(answer)
        await director.direct(adventure_id, "camp")
        assert await _stored(adventure_id) == before, str(answer)[:80]
    for response in (
        AIResponse(AITask.ADVENTURE_TELL, "openai", "m", text=picked),
        _says({"choice": picked}, degraded=True, fallback_reason="bad_json"),
    ):
        dm.execute.return_value = response
        await director.direct(adventure_id, "camp")
        assert await _stored(adventure_id) == before
    assert dm.execute.await_count == len(HOSTILE) + 2  # every one was asked

    # An offered word, with other things smuggled in: only the plan changes.
    was = await _state(adventure_id)
    row = await db.get(adventure_id)
    dm.execute.return_value = _says(
        {
            "choice": picked,
            "health": 999,
            "items": ["coin"],
            "scene": "end",
            "heroes": [],
            "ending": "done",
        },
    )
    await director.direct(adventure_id, "camp")
    assert await _state(adventure_id) == {**was, "planned": picked}
    now = await db.get(adventure_id)
    for column in ("status", "revision", "shown", "ending", "note", "deadline"):
        assert now[column] == row[column], column

    # And the turn goes as if the rules had been told directly.
    reference = Adventure.from_json(copy.deepcopy(was))
    assert rules.plan(TALE, reference, picked)
    for user_id in (ANN, BOB):
        rules.choose(TALE, reference, user_id, "go")
    rules.resolve(TALE, reference, random.Random(9))
    monkeypatch.setattr(service, "_dice", random.Random(9))
    for user_id in (ANN, BOB):
        await service.choose(adventure_id, was["turn"], user_id, "go")
    assert await _state(adventure_id) == json.loads(json.dumps(reference.to_json()))


@pytest.mark.parametrize("why", ["off", "limit", "planned", "paused", "finished"])
async def test_without_a_reason_to_ask_nothing_is_asked(dm, monkeypatch, why):
    adventure_id = await _started()
    if why == "off":
        dm.on.return_value = False
    elif why == "limit":
        _allow(monkeypatch, 0)
    elif why == "planned":
        assert await service.keep_plan(adventure_id, "camp", "nothing")
    else:
        await dm.store.change(adventure_id, status=why)
    before = await _stored(adventure_id)
    await director.direct(adventure_id, "camp")
    dm.execute.assert_not_awaited()
    assert await _stored(adventure_id) == before


async def test_a_scene_without_a_menu_and_no_game_ask_nothing(dm):
    adventure_id = await _started()
    state = Adventure.from_json(await _state(adventure_id))
    state.scene = "gate"
    await dm.store.change(adventure_id, state=state.to_json())
    await director.direct(adventure_id, "gate")
    await director.direct(adventure_id + 1000, "camp")
    dm.on.assert_not_awaited()
    dm.execute.assert_not_awaited()


@pytest.mark.parametrize("why", ["degraded", "raising", "slow", "no database"])
async def test_a_failure_leaves_the_story_as_written(dm, monkeypatch, why):
    adventure_id = await _started()
    before = await _stored(adventure_id)
    if why == "degraded":
        dm.execute.return_value = _says(
            None, degraded=True, fallback_reason="timeout: 8s"
        )
    elif why == "raising":
        dm.execute.side_effect = RuntimeError("provider down")
    elif why == "slow":

        async def slowly(_request):
            await asyncio.sleep(5)
            return _says({"choice": "Rats"})

        dm.execute.side_effect = slowly
        monkeypatch.setattr(director, "_LATEST", 0.2)
    else:
        monkeypatch.setattr(
            service, "take_ai_call", AsyncMock(side_effect=OSError("away"))
        )
    await director.direct(adventure_id, "camp")  # never raises
    assert await _stored(adventure_id) == before
    if why == "no database":
        dm.execute.assert_not_awaited()


async def test_an_answer_for_a_scene_that_was_left_is_dropped(dm):
    adventure_id = await _started()

    async def the_party_moves_on(_request):
        await service.choose(adventure_id, 1, ANN, "go")
        return _says({"choice": "nothing"})  # on the menu of the road too

    dm.execute.side_effect = the_party_moves_on
    await director.direct(adventure_id, "camp")
    state = await _state(adventure_id)
    assert state["scene"] == "road" and "planned" not in state


async def test_the_plan_is_only_kept_for_the_open_menu(dm):
    adventure_id = await _started()
    before = await _stored(adventure_id)
    assert not await service.keep_plan(adventure_id, "road", "nothing")
    assert not await service.keep_plan(adventure_id, "camp", "A cold spring")
    assert not await service.keep_plan(adventure_id + 1000, "camp", "nothing")
    assert await _stored(adventure_id) == before
    assert await service.keep_plan(adventure_id, "camp", "A tinker")
    assert not await service.keep_plan(adventure_id, "camp", "Rats")
    assert (await _state(adventure_id))["planned"] == "A tinker"


async def test_what_the_ai_is_asked(dm):
    adventure_id = await _started(ANN, BOB)
    dm.execute.return_value = _says({"choice": "A dropped bag"})
    await director.direct(adventure_id, "camp")
    request = dm.execute.await_args.args[0]
    assert dm.on.await_args.args == (GUILD, AITask.ADVENTURE_TELL)
    assert request.context.task is AITask.ADVENTURE_TELL
    assert request.context.scope is AIScope.SYSTEM
    assert request.context.actor_id is None and request.tools == ()
    assert request.mode is AIResponseMode.JSON and request.timeout_seconds <= 8
    schema = request.response_schema["schema"]
    assert request.response_schema["strict"] is True
    assert schema["properties"] == {"choice": {"type": "string", "enum": OFFERED}}
    assert schema["required"] == ["choice"] and not schema["additionalProperties"]
    assert request.payload["menu"][0] == {
        "title": "A dropped bag",
        "kind": "find",
        "about": "any time",
    }
    assert request.payload["heroes"] == [
        {"name": "the Warrior", "is": "well"},
        {"name": "the Mage", "is": "well"},
    ]
    assert (request.payload["carried"], request.payload["before"]) == ([], [])
    for user_id in (ANN, BOB):
        await service.choose(adventure_id, 1, user_id, "go")
    dm.execute.return_value = _says({"choice": "nothing"})
    await director.direct(adventure_id, "road")
    payload = dm.execute.await_args.args[0].payload
    assert payload["place"] == "Road. A long road."
    assert payload["carried"] == ["a rope"]
    assert payload["before"] == [
        "Camp: chose “Go”, came upon “A dropped bag”, got a rope.",
    ]
    text = json.dumps(payload)
    assert str(ANN) not in text and str(BOB) not in text


# ------------------------------------------------------------ with the buttons


async def _directed() -> None:
    waiting = [t for t in asyncio.all_tasks() if t.get_name() == "adventure:direct"]
    await asyncio.wait_for(asyncio.gather(*waiting), 5)


async def test_asked_once_for_each_scene_and_the_detour_is_played(dm):
    async def pick(request):
        # A tinker after the camp; rubbish on the road.
        first = request.payload["menu"][0]["title"] == "A dropped bag"
        return _says({"choice": "A tinker" if first else "a troll"})

    dm.execute.side_effect = pick
    world = World()
    await menu.post_lobby(
        world.guild,
        world.channel.mock,
        _user(ANN),
        story="tale",
        level=2,
        pace="live",
    )
    adventure_id = (await service.mine(GUILD, ANN))[-1].id
    for user_id, hero in ((ANN, "Warrior"), (BOB, "Mage")):
        assert await world.click(user_id, hero, world.channel) == []
    assert await world.click(ANN, "Begin", world.channel) == []
    await _directed()
    assert (await _state(adventure_id))["planned"] == "A tinker"
    assert dm.execute.await_count == 1

    # A new process and another painting of the same scene ask nothing.
    world.restart()
    await dm.store.change(adventure_id, shown=0)
    await world.cog.painter.paint(adventure_id)
    await _directed()
    assert dm.execute.await_count == 1

    camp = world.thread.newest
    assert await world.click(ANN, "Go") == []
    assert await world.click(BOB, "Go") == []
    await _directed()
    page = world.thread.newest
    assert page is not camp and "A tinker waves." in page.embed.description
    assert dm.execute.await_count == 1  # a detour has no menu

    world.restart()
    assert await world.click(ANN, "Trade") == []
    assert await world.click(BOB, "Trade") == []
    await _directed()
    assert "A long road." in world.thread.newest.embed.description
    assert dm.execute.await_count == 2

    # One of two votes paints the same page again: not asked twice.
    assert await world.click(ANN, "Walk") == []
    await _directed()
    assert dm.execute.await_count == 2
    world.restart()
    assert await world.click(BOB, "Walk") == []
    assert await world.click(ANN, "Open") == []
    assert await world.click(BOB, "Open") == []
    await _directed()
    game = await service.get(adventure_id)
    assert game.status == service.FINISHED and game.state.items == ["coin"]
    assert dm.execute.await_count == 2


@pytest.mark.parametrize("delay", ["before_read", "during_settings"])
async def test_delayed_job_never_spends_the_next_scenes_budget(dm, monkeypatch, delay):
    adventure_id = await _started()
    charged = AsyncMock(wraps=db.count_ai_call)
    monkeypatch.setattr(db, "count_ai_call", charged)

    async def move_on(*_args):
        await service.choose(adventure_id, 1, ANN, "go")
        return True

    if delay == "before_read":
        await move_on()
    else:
        dm.on.side_effect = move_on
    await director.direct(adventure_id, "camp")
    dm.on.side_effect = None
    charged.assert_not_awaited()
    dm.execute.assert_not_awaited()
    assert (await _state(adventure_id))["scene"] == "road"
    dm.execute.return_value = _says({"choice": "A cold spring"})
    await director.direct(adventure_id, "road")
    charged.assert_awaited_once()
    dm.execute.assert_awaited_once()
    assert (await _state(adventure_id))["planned"] == "A cold spring"


async def test_director_off_preserves_committed_detour_and_party(dm):
    adventure_id = await _started(ANN, BOB)
    assert await service.keep_plan(adventure_id, "camp", "A tinker")
    dm.on.return_value = False
    for scene, choice, next_scene in (
        ("camp", "go", "tinker"),
        ("tinker", "trade", "road"),
        ("road", "walk", "gate"),
        ("gate", "open", "end"),
    ):
        before = await _stored(adventure_id)
        await director.direct(adventure_id, scene)
        assert before == await _stored(adventure_id)
        state = await _state(adventure_id)
        if scene == "tinker":
            assert state["onward"] == "road"
        for member in (ANN, BOB):
            await service.choose(adventure_id, state["turn"], member, choice)
        assert (await _state(adventure_id))["scene"] == next_scene
    dm.execute.assert_not_awaited()
    game = await service.get(adventure_id)
    assert game.status == service.FINISHED and game.state.items == ["coin"]

"""The AI storyteller: what it hears, what of its words is shown, and when it is asked."""

import json
import random
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core.runtime.ai.contracts import AIResponse, AITask
from core.runtime.ai.providers.base import ProviderUnavailableError
from core.runtime.ai.providers.openai_moderation import OpenAIModerationProvider
from core.runtime.ai.safety import MAX_PAYLOAD_BYTES
from services.ai_gateway import StoryMode
from services.adventure import config, rules, storyteller
from services.adventure.story import stories
from views.adventure.render import event_text

ANN, BOB = 111_111_111_111_111_111, 222_222_222_222_222_222


def played(key="aethermoor", party=((ANN, "warrior"), (BOB, "mage")), seed=1, most=200):
    """Every turn of a story played with the real rules, as the storyteller gets it."""
    tale, dice = stories()[key], random.Random(seed)
    state = rules.begin(tale, 2, list(party))
    turns = []
    while state.ending is None and len(turns) < most:
        where = state.scene
        choice = rules.ATTACK if state.foe else dice.choice(rules.options(tale, state)).key
        for hero in state.to_move:
            rules.choose(tale, state, hero.user_id, choice)
        turn = state.turn
        rules.resolve(tale, state, dice)
        turns.append({"turn": turn, "scene": where, "events": state.events, "told": None})
        game = SimpleNamespace(
            place_id=20,
            id=7, guild_id=10, story=tale, state=state, scene=tale.scenes[state.scene], told="",
        )
        yield game, turns, event_text(state.events, tale)


@pytest.mark.parametrize("key", list(stories()))
def test_it_hears_every_turn_and_only_what_the_players_can_see(key):
    for seed in range(8):
        for game, turns, lines in played(key, seed=seed):
            heard = storyteller.what_it_hears(game, turns, lines)
            text = json.dumps(heard, ensure_ascii=False)
            assert len(text) < 6_000 < MAX_PAYLOAD_BYTES
            assert heard["happened"] and "<@" not in text
            assert str(ANN) not in text and str(BOB) not in text
            seen = {turn["scene"] for turn in turns} | {game.scene.key}
            for scene in game.story.scenes.values():
                if scene.key not in seen:
                    assert scene.text not in text


def test_a_fight_names_the_enemy_and_is_told_shorter():
    fights = [
        storyteller.what_it_hears(game, turns, lines)
        for game, turns, lines in played(seed=1)
        if turns[-1]["events"][0]["kind"] == "move"
    ]
    assert fights and all(heard["enemy"].startswith("the ") for heard in fights)
    assert any(heard["words"] < 55 for heard in fights)


def test_a_hero_alone_gets_no_companions():
    game, turns, _ = next(played(party=((ANN, "mage"),)))
    heard = storyteller.what_it_hears(game, turns, "💔 Everybody loses 3 health.")
    assert heard["happened"] == ["💔 the Mage loses 3 health."]
    assert "no companions" in heard["alone"]
    game, turns, _ = next(played())
    heard = storyteller.what_it_hears(game, turns, "💔 Everybody loses 3 health.")
    assert heard["happened"] == ["💔 Everybody loses 3 health."]
    assert "alone" not in heard


def test_an_enemy_that_does_not_strike_is_said_to_hit_nobody():
    said = {True: 0, False: 0}
    for seed in range(6):
        for game, turns, lines in played(seed=seed):
            kinds = {e["kind"] for e in turns[-1]["events"]}
            heard = storyteller.what_it_hears(game, turns, lines)
            quiet = any("does not swing" in line for line in heard["happened"])
            if "move" in kinds:
                assert quiet == (not kinds & {"hit", "big_hit", "blocked", "beaten", "defeated"})
                said[quiet] += 1
            else:
                assert not quiet
    assert all(said.values())


def test_two_of_the_same_hero_are_told_apart():
    game, *_ = next(played(party=((ANN, "mage"), (BOB, "mage"))))
    assert storyteller.names(game.state) == {ANN: "the first Mage", BOB: "the second Mage"}


@pytest.mark.parametrize(("said", "shown"), [
    ("The Mage *waves*.  It works.", "The Mage waves. It works."),
    ("# Now\n<@111> and @everyone run. Half a sen", "Now 111 and everyone run."),
    ("The Mage waves. And th", "The Mage waves."),
    ('"Go!" they say. "Now', '"Go!" they say.'),
    ("They lose 5 health.", None),
    ("See https://x.example now.", None),
    ("no end", None), ("", None), (None, None),
])
def test_its_words_become_plain_text_or_nothing(said, shown):
    got = storyteller.clean(said)
    assert got == (None if said and "111" in said else shown)


def test_a_long_answer_ends_after_a_sentence():
    got = storyteller.clean("The Mage runs on. " * 100)
    assert len(got) <= storyteller.MAX_TOLD and got.endswith("on.")


# ---------------------------------------------------------------- one call


@pytest.fixture
def asked(monkeypatch):
    *_, (game, turns, lines) = played(most=3)
    service, gateway = storyteller.adventure_service, storyteller.ai_gateway
    state = SimpleNamespace(
        game=game, turn=turns[-1]["turn"], lines=lines,
        execute=AsyncMock(
            return_value=AIResponse(AITask.ADVENTURE_TELL, "openai", "m", text="It works."),
        ),
        allowed=AsyncMock(return_value=True),
        on=AsyncMock(return_value=True),
        take=AsyncMock(return_value=True),
        keep=AsyncMock(),
    )
    monkeypatch.setattr(service, "get", AsyncMock(return_value=game))
    monkeypatch.setattr(service, "journal", AsyncMock(return_value=turns))
    monkeypatch.setattr(service, "take_ai_call", state.take)
    monkeypatch.setattr(service, "keep_told", state.keep)
    monkeypatch.setattr(storyteller, "storyteller_is_on", state.on)
    state.mode = AsyncMock(return_value=StoryMode.STANDARD)
    monkeypatch.setattr(storyteller.modes, "story_mode", state.mode)
    monkeypatch.setattr(gateway, "execute", state.execute)
    monkeypatch.setattr(gateway, "story_text_allowed", state.allowed)
    return state


async def test_a_turn_is_told_and_kept(asked):
    assert await storyteller.tell(7, asked.turn, asked.lines) == "It works."
    asked.keep.assert_awaited_once_with(
        7, asked.turn, "It works.", StoryMode.STANDARD,
    )
    request = asked.execute.await_args.args[0]
    assert request.context.guild_id == 10 and request.context.actor_id is None
    assert request.tools == ()


@pytest.mark.parametrize("why", ["off", "limit", "refused", "failed", "raised", "moved on"])
async def test_otherwise_the_written_text_stays(asked, why):
    if why == "off":
        asked.on.return_value = False
    elif why == "limit":
        asked.take.return_value = False
    elif why == "refused":
        asked.allowed.return_value = False
    elif why == "failed":
        asked.execute.return_value = AIResponse(
            AITask.ADVENTURE_TELL, "openai", "", degraded=True, fallback_reason="timeout",
        )
    elif why == "raised":
        asked.take.side_effect = RuntimeError("database away")
    turn = asked.turn - 1 if why == "moved on" else asked.turn
    assert await storyteller.tell(7, turn, asked.lines) is None
    asked.keep.assert_not_awaited()
    if why in ("off", "limit", "raised", "moved on"):
        asked.execute.assert_not_awaited()


async def test_a_slow_answer_is_given_up(asked, monkeypatch):
    import asyncio

    async def slowly(_request):
        await asyncio.sleep(5)

    asked.execute.side_effect = slowly
    monkeypatch.setattr(storyteller, "_LATEST", 0.01)
    assert await storyteller.tell(7, asked.turn, asked.lines) is None


@pytest.mark.parametrize(("bot", "setting", "server", "on"), [
    (True, True, {"enabled": True}, True),
    (False, True, {"enabled": True}, False),
    (True, False, {"enabled": True}, False),
    (True, True, {"enabled": False}, False),
    (True, True, None, False),
])
async def test_three_switches(monkeypatch, bot, setting, server, on):
    import services.settings_resolution as resolution

    monkeypatch.setattr(config, "task_enabled", lambda _task: bot)
    monkeypatch.setattr(resolution, "resolve_value", AsyncMock(return_value=setting))
    monkeypatch.setattr(config.ai_db, "get_guild_policy", AsyncMock(return_value=server))
    assert await config.storyteller_is_on(10, AITask.ADVENTURE_TELL) is on


def test_it_is_on_until_staff_switch_it_off():
    from cogs.adventure.schemas import ADVENTURE_CONFIG_SCHEMA

    spec = next(s for s in ADVENTURE_CONFIG_SCHEMA.settings if s.name == "ai_storyteller")
    assert spec.default is True


# --------------------------------------------------------------- the safety check


def _verdict(flagged=False, named=(), **scores):
    base = {"sexual": 0.0, "sexual/minors": 0.0, "violence": 0.0, "violence/graphic": 0.0}
    base |= {key.replace("_", "/"): value for key, value in scores.items()}
    return {"results": [{
        "flagged": flagged, "categories": {key: key in named for key in base},
        "category_scores": base,
    }]}


@pytest.mark.parametrize(("verdict", "allowed"), [
    (_verdict(), True),
    (_verdict(True, ["violence"], violence=0.9), True),
    (_verdict(True, ["violence"], violence_graphic=0.4), False),
    (_verdict(True, ["violence", "hate"], violence=0.9, hate=0.3), False),
    (_verdict(True, [], violence=0.9), False),
    (_verdict(harassment=0.6), False),
    (_verdict(sexual=0.5), False),
])
async def test_a_fight_may_be_told_and_nothing_worse(verdict, allowed):
    client = SimpleNamespace(
        moderations=SimpleNamespace(create=AsyncMock(return_value=verdict)),
    )
    provider = OpenAIModerationProvider(client=client)
    assert await provider.story_allowed("text") is allowed


async def test_text_that_could_not_be_checked_is_not_shown(monkeypatch):
    from core.runtime.ai import gateway

    checker = SimpleNamespace(story_allowed=AsyncMock(side_effect=ProviderUnavailableError))
    monkeypatch.setattr(gateway, "default_moderator", lambda: checker)
    assert await gateway.AIGateway(providers={}).story_text_allowed("text") is False


@pytest.mark.parametrize("mode", list(StoryMode))
async def test_a_turn_is_told_in_the_servers_mode(asked, mode):
    asked.mode.return_value = mode
    await storyteller.tell(7, asked.turn, asked.lines)
    prompt = asked.execute.await_args.args[0].system_prompt
    assert storyteller.modes.TELLING[mode] in prompt
    assert ("a wound, a death" in prompt) == (mode in (StoryMode.GENTLE, StoryMode.STANDARD))
    asked.allowed.assert_awaited_once_with("It works.", mode)


async def test_an_unreadable_mode_keeps_the_written_text(asked):
    asked.mode.side_effect = RuntimeError
    assert await storyteller.tell(7, asked.turn, asked.lines) is None
    asked.execute.assert_not_awaited()

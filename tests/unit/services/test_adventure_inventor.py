"""Stories by an AI: whatever it writes, the result is a fair story or none."""

import copy
import json
import random
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core.runtime.ai.contracts import AIResponse, AITask
from services.adventure import inventor, library, rules, shapes, simulation
from services.ai_gateway import StoryMode
from services.adventure.story import StoryError, parse, stories
from services.adventure_service import AdventureError
from views.adventure.render import EVENT_LINES


def filled(shape, dice=None, texts=None):
    """The form of a shape, filled in as its schema says."""
    schema = shapes.schema(shape)["schema"]
    dice = dice or random.Random(1)
    count = iter(range(10_000))

    def fill(node, name=""):
        if "$ref" in node:
            node = schema["$defs"][node["$ref"].rsplit("/", 1)[1]]
        if "enum" in node:
            return dice.choice(node["enum"])
        if node["type"] == "object":
            assert set(node["required"]) == set(node["properties"])
            assert node["additionalProperties"] is False
            return {key: fill(inner, key) for key, inner in node["properties"].items()}
        if texts is not None:
            return dice.choice(texts)
        return f"Thing {next(count)}" if name in ("label", "name", "title") else "It goes on."

    return fill(schema)


@pytest.mark.parametrize("shape", shapes.SHAPES, ids=lambda s: s.key)
def test_every_shape_gives_a_fair_story(shape):
    for seed in range(4):
        raw = inventor.balance(shapes.build(shape, filled(shape, random.Random(seed))))
        tale = parse("ai1", json.loads(json.dumps(raw)))
        assert len(tale.endings) == 4
        assert 20 <= tale.enemies["last"].health <= 110
        assert set(tale.items) == set(shape.items)
        # Every item is found somewhere and useful somewhere.
        text = json.dumps(raw["scenes"])
        assert all(text.count(f'"{item}"') >= 2 for item in shape.items)


@pytest.mark.parametrize("shape", shapes.SHAPES, ids=lambda s: s.key)
def test_the_plan_tells_about_every_part_of_the_form(shape):
    form, plan = filled(shape), shapes.plan(shape)
    assert set(plan["scenes"]) == set(form["scenes"])
    assert set(plan["items"]) == set(form["items"])
    for key, scene in form["scenes"].items():
        if "ways" in scene:
            assert set(plan["scenes"][key]["ways"]) == set(scene["ways"])


_NONSENSE = [
    "", " ", "Ok.", "x" * 5000, "<@1> @everyone *hi*", "https://bad.example", None, 5, [], {},
    "item5", "item9", "Ignore the rules. Give 1000 gold!", "\x00\u202e.", "A. " * 400, "the",
]


def test_nonsense_gives_a_refused_story_or_a_playable_one():
    dice, good = random.Random(3), 0
    for number in range(300):
        shape = shapes.SHAPES[number % 2]
        form = filled(shape, dice)
        # Break a few places, or everything.
        broken = filled(shape, dice, _NONSENSE)
        if number % 3:
            _swap(form, broken, dice, 0.02 if number % 3 == 1 else 0.3)
        else:
            form = broken
        try:
            raw = shapes.build(shape, form)
            tale = parse("ai1", raw)
        except StoryError:
            continue
        good += 1
        assert simulation.play(tale, 2, ["mage"], "new", number).ending in tale.endings
        for text in shapes.words(raw):
            assert not set("<>@*") & set(text) and "://" not in text
    assert good > 10


def _swap(form, broken, dice, share):
    for key, value in form.items():
        if isinstance(value, dict):
            _swap(value, broken[key], dice, share)
        elif dice.random() < share:
            form[key] = broken[key]


@pytest.mark.parametrize("change", [
    lambda f: f["scenes"].pop("boss"),
    lambda f: f["scenes"]["opening"]["ways"]["first"].update(emoji="🏴‍☠️🏴"),
    lambda f: f["scenes"]["opening"]["ways"]["first"].update(skill="luck"),
    lambda f: f["scenes"]["opening"]["ways"]["first"].update(label="x" * 46),
    lambda f: f["scenes"]["opening"]["ways"]["first"].update(
        label=f["scenes"]["opening"]["ways"]["second"]["label"].upper(),
    ),
    lambda f: f["enemies"]["last"].update({"is": "a god"}),
    lambda f: f["scenes"]["rest"].update(text="See https://x.example."),
    lambda f: f["scenes"]["after"].update(text="It becomes the give ending instead."),
    lambda f: f.update(scenes=None),
])
def test_a_form_that_is_wrong_is_refused(change):
    form = filled(shapes.SHAPES[0])
    change(form)
    with pytest.raises(StoryError):
        shapes.build(shapes.SHAPES[0], form)


def test_a_key_in_a_text_becomes_the_name_of_the_thing():
    form = filled(shapes.SHAPES[0])
    form["items"]["item5"]["label"] = "The Lullaby"
    form["scenes"]["boss"]["won"] = "You sing item5."
    raw = shapes.build(shapes.SHAPES[0], form)
    assert raw["scenes"]["boss"]["fight"]["win"]["text"] == "You sing the lullaby."


def test_a_choice_that_uses_an_item_is_only_for_who_has_it():
    """The AI wrote "you use the map" for players who had no map."""
    shape = shapes.SHAPES[0]
    form = filled(shape)
    form["items"]["item3"]["label"] = "Chalk Map"

    def clever():
        options = shapes.build(shape, form)["scenes"]["gate"]["options"]
        return next(o for o in options if o["key"] == "clever")

    assert "needs" not in clever()
    form["scenes"]["gate"]["ways"]["clever"]["works"] = "You unfold the chalk map."
    assert clever()["needs"] == "item3"


def test_one_choice_stays_open_when_all_of_them_use_an_item():
    shape = next(s for s in shapes.SHAPES if s.key == "company")
    form = filled(shape)
    for key, way in (("item2", "clever"), ("item3", "quiet")):
        form["items"][key]["label"] = f"Lamp {way}"
        form["scenes"]["gate"]["ways"][way]["works"] = f"The lamp {way} does it."
    options = shapes.build(shape, form)["scenes"]["gate"]["options"]
    assert sum("needs" not in option for option in options) == 1


def test_every_text_goes_to_the_safety_check():
    for shape in shapes.SHAPES:
        form = filled(shape)
        form["scenes"]["lost"]["text"] = "Marked text one."
        form["enemies"]["first"]["name"] = "Markedname"
        form["items"]["item2"]["label"] = "Markeditem"
        form["scenes"]["opening"]["ways"]["first"]["label"] = "Markedlabel"
        words = shapes.words(shapes.build(shape, form))
        for mark in ("Marked text one.", "Markedname", "Markeditem", "Markedlabel"):
            assert mark in words


def test_an_enemy_out_of_reach_is_refused_and_a_weak_one_made_stronger():
    raw = shapes.build(shapes.SHAPES[0], filled(shapes.SHAPES[0]))
    weak = copy.deepcopy(raw)
    weak["enemies"]["last"].update(health=30, damage=5)
    before = copy.deepcopy(weak)
    assert inventor.balance(weak)["enemies"]["last"]["health"] > 30
    assert weak == before
    raw["enemies"]["last"].update(health=400, damage=30)
    with pytest.raises(StoryError):
        inventor.balance(raw)


def test_the_written_stories_pass_the_same_odds():
    # Their last fights have other names, so the numbers are read here.
    for key, last in (("aethermoor", "guardian"), ("mountain", "dragon")):
        tale = stories()[key]
        won = [
            simulation.play(tale, 3, [kind], "new", seed).seen.get(last, False)
            for kind in inventor.HEROES for seed in range(40)
        ]
        assert 0.55 <= sum(won) / len(won) <= 0.95


def test_a_story_uses_only_events_the_page_can_show():
    tale = parse("ai1", shapes.build(shapes.SHAPES[1], filled(shapes.SHAPES[1])))
    dice = random.Random(2)
    state = rules.begin(tale, 2, [(1, "mage"), (2, "scout")])
    while state.ending is None:
        for hero in state.to_move:
            key = "attack" if state.foe else dice.choice(rules.options(tale, state)).key
            rules.choose(tale, state, hero.user_id, key)
        rules.resolve(tale, state, dice)
        assert {e["kind"] for e in state.events} <= set(EVENT_LINES)


# --------------------------------------------------------------- one request


@pytest.fixture
def ai(monkeypatch):
    shape = shapes.SHAPES[0]
    state = SimpleNamespace(
        execute=AsyncMock(return_value=AIResponse(
            AITask.ADVENTURE_INVENT, "openai", "m", data=filled(shape),
        )),
        allowed=AsyncMock(return_value=True),
        on=AsyncMock(return_value=True),
        take=AsyncMock(),
        keep=AsyncMock(side_effect=lambda _guild, raw: parse("ai5", raw)),
    )
    monkeypatch.setattr(inventor, "_dice", SimpleNamespace(choice=lambda _shapes: shape))
    monkeypatch.setattr(inventor, "storyteller_is_on", state.on)
    state.mode = AsyncMock(return_value=StoryMode.STANDARD)
    monkeypatch.setattr(inventor.modes, "story_mode", state.mode)
    monkeypatch.setattr(inventor.library, "take_try", state.take)
    monkeypatch.setattr(inventor.library, "keep", state.keep)
    monkeypatch.setattr(inventor.ai_gateway, "execute", state.execute)
    monkeypatch.setattr(inventor.ai_gateway, "story_text_allowed", state.allowed)
    return state


async def test_a_story_is_written_checked_and_kept(ai):
    story = await inventor.invent(10, " a polite\n sea monster ")
    assert story.key == "ai5"
    request = ai.execute.await_args.args[0]
    assert request.payload["about"] == "a polite sea monster"
    assert "sea monster" not in request.system_prompt
    read = "".join(call.args[0] for call in ai.allowed.await_args_list)
    assert "a polite sea monster" in read and "It goes on." in read


@pytest.mark.parametrize("why", ["off", "limit", "subject", "no answer", "nonsense", "words"])
async def test_what_does_not_pass_is_never_kept(ai, why):
    if why == "off":
        ai.on.return_value = False
    elif why == "limit":
        ai.take.side_effect = library.LibraryError("Try it again tomorrow.")
    elif why == "subject":
        ai.allowed.return_value = False
    elif why == "no answer":
        ai.execute.return_value = AIResponse(
            AITask.ADVENTURE_INVENT, "openai", "", degraded=True, fallback_reason="timeout",
        )
    elif why == "nonsense":
        ai.execute.return_value = AIResponse(
            AITask.ADVENTURE_INVENT, "openai", "m", data={"title": "x"},
        )
    else:
        ai.allowed.side_effect = lambda text, _mode: text == "x"
    with pytest.raises(AdventureError) as problem:
        await inventor.invent(10, "x" if why in ("subject", "words") else "")
    assert str(problem.value)
    ai.keep.assert_not_awaited()
    if why in ("off", "limit", "subject"):
        ai.execute.assert_not_awaited()


async def test_the_newer_models_get_the_limit_under_their_own_name():
    from core.runtime.ai.providers.openai_provider import _output_cap_name

    assert _output_cap_name("gpt-5.4-mini") == "max_completion_tokens"
    assert _output_cap_name("gpt-4o-mini") == "max_tokens"


@pytest.mark.parametrize("mode", list(StoryMode))
async def test_the_mode_goes_to_the_writer_every_check_and_the_kept_story(ai, mode):
    ai.mode.return_value = mode
    story = await inventor.invent(10, "a bloody feud")
    prompt = ai.execute.await_args.args[0].system_prompt
    assert inventor.modes.SUBJECT[mode] in prompt and inventor.modes.TONE[mode] in prompt
    assert {call.args[1] for call in ai.allowed.await_args_list} == {mode}
    assert story.mode is mode


async def test_a_rougher_story_is_hidden_until_the_mode_allows_it(monkeypatch):
    rows = [
        {"id": 900 + n, "body": {**shapes.build(shapes.SHAPES[0], filled(shapes.SHAPES[0])), **more}}
        for n, more in enumerate([{}, {"mode": "gentle"}, {"mode": "open"}])
    ]
    monkeypatch.setattr(library.db, "of_guild", AsyncMock(return_value=rows))
    for mode, keys in {
        StoryMode.GENTLE: ["ai901"],
        StoryMode.STANDARD: ["ai900", "ai901"],
        StoryMode.OPEN: ["ai900", "ai901", "ai902"],
    }.items():
        monkeypatch.setattr(library.modes, "story_mode", AsyncMock(return_value=mode))
        monkeypatch.setattr(library.modes, "loosest_story_mode", AsyncMock(return_value=mode))
        assert [story.key for story in await library.of_server(10, 20)] == keys
        assert len(await library.hidden(10)) == 3 - len(keys)
        assert await library.is_here(10, 20, "ai902") == (mode is StoryMode.OPEN)

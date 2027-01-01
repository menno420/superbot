"""The admin panel for how rough stories and pictures may get."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest

from services.ai_gateway import PictureLevel, StoryMode
from services.settings_mutation import UnauthorizedSettingsMutationError
from views.adventure import modes as panel


@pytest.fixture
async def world(monkeypatch):
    state = SimpleNamespace(
        story=StoryMode.STANDARD, picture=PictureLevel.STANDARD, save=AsyncMock(),
        edit=AsyncMock(), say=AsyncMock(),
        press=SimpleNamespace(guild="guild", user=SimpleNamespace(id=1)), places={},
    )

    async def save(_guild, subsystem, name, value, _user):
        assert subsystem == "adventure"
        if name == "story_mode":
            state.story = StoryMode(value)
        else:
            state.picture = PictureLevel(value)

    state.save.side_effect = save
    monkeypatch.setattr(panel, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(panel, "safe_edit", state.edit)
    monkeypatch.setattr(panel, "safe_followup", state.say)
    monkeypatch.setattr(panel, "SettingsMutationPipeline", lambda: SimpleNamespace(set_value=state.save))

    async def story_mode(_guild, channel):
        own = state.places.get(channel, {}).get("story_mode")
        return StoryMode(own) if own else state.story

    async def picture_level(_guild, channel):
        own = state.places.get(channel, {}).get("picture_level")
        return PictureLevel(own) if own else state.picture

    async def choose(_guild, channel, name, value, _user):
        own = state.places.setdefault(channel, {})
        own.pop(name, None)
        if value is not None:
            own[name] = value
        if not own:
            del state.places[channel]

    monkeypatch.setattr(panel.places, "of_guild", AsyncMock(side_effect=lambda _g: dict(state.places)))
    monkeypatch.setattr(panel.places, "choose", choose)
    monkeypatch.setattr(panel.limits, "of_guild", AsyncMock(return_value=panel.limits.Limits()))

    monkeypatch.setattr(panel.modes, "story_mode", story_mode)
    monkeypatch.setattr(panel.modes, "picture_level", picture_level)
    state.hidden = []
    monkeypatch.setattr(panel.library, "hidden", AsyncMock(side_effect=lambda _g: list(state.hidden)))
    state.embed, state.view = await panel.open_modes(
        SimpleNamespace(id=1), SimpleNamespace(id=10), SimpleNamespace(id=20),
    )
    return state


async def choose(world, which, value):
    select = world.view.children[which]
    select._values = [value]
    await select.callback(world.press)


async def test_it_explains_every_choice_and_what_stays_forbidden(world):
    text = str(world.embed.to_dict())
    for about in (*panel.modes.STORY_MODES.values(), *panel.modes.PICTURE_LEVELS.values()):
        assert about.line in text
    assert panel.modes.NEVER in text
    assert all(len(field.value) <= 1024 for field in world.embed.fields)
    assert world.view.REQUIRED_PERMISSION == "administrator"


async def test_a_choice_is_saved_and_shown(world):
    await choose(world, 1, "gentle")
    await choose(world, 2, "bold")
    assert (world.story, world.picture) == (StoryMode.GENTLE, PictureLevel.BOLD)
    chosen = [o.value for s in world.view.children[1:3] for o in s.options if o.default]
    assert chosen == ["gentle", "bold"]


async def test_open_asks_first(world):
    await choose(world, 1, "open")
    world.save.assert_not_awaited()
    yes, no = world.view.children
    await no.callback(world.press)
    assert world.story is StoryMode.STANDARD
    assert isinstance(world.view.children[1], discord.ui.Select)
    await yes.callback(world.press)
    assert world.story is StoryMode.OPEN


async def test_a_refused_save_says_so_and_changes_nothing(world):
    world.save.side_effect = UnauthorizedSettingsMutationError("no")
    await choose(world, 1, "mature")
    assert "admins" in world.say.await_args.args[1]
    assert world.view.story is StoryMode.STANDARD


async def test_admins_can_remove_a_hidden_story(world, monkeypatch):
    assert len(world.view.children) == 4
    world.hidden = [SimpleNamespace(key="ai5", title="Gore Hall", mode=StoryMode.OPEN)]
    await choose(world, 1, "gentle")
    remove = AsyncMock(side_effect=lambda *_: world.hidden.clear())
    monkeypatch.setattr(panel.library, "remove", remove)
    await choose(world, 3, "ai5")
    remove.assert_not_awaited()
    await world.view.children[0].callback(world.press)
    remove.assert_awaited_once_with(10, "ai5")
    assert len(world.view.children) == 4


async def test_a_hidden_story_that_is_played_stays(world, monkeypatch):
    world.hidden = [SimpleNamespace(key="ai5", title="Gore Hall", mode=StoryMode.OPEN)]
    await choose(world, 1, "gentle")
    monkeypatch.setattr(panel.library, "remove", AsyncMock(
        side_effect=panel.library.LibraryError("Somebody is playing this story.")))
    await choose(world, 3, "ai5")
    await world.view.children[0].callback(world.press)
    assert "playing" in world.say.await_args.args[1]
    assert len(world.view.children) == 5


async def test_one_channel_gets_its_own_mode_and_can_follow_the_server_again(world):
    here = world.view.children[-1]
    assert here.label == "Only this channel"
    await here.callback(world.press)
    assert world.view.channel_id == 20
    assert "same as the server" in str(world.view.embed().to_dict())
    await choose(world, 1, "gentle")
    assert world.places == {20: {"story_mode": "gentle"}} and world.story is StoryMode.STANDARD
    await world.view.children[-1].callback(world.press)  # back to the whole server
    assert world.view.channel_id is None and world.view.story is StoryMode.STANDARD
    assert "<#20>: stories Gentle" in str(world.view.embed().to_dict())
    world.view.children[0]._values = [SimpleNamespace(id=20)]
    await world.view.children[0].callback(world.press)
    assert world.view.story is StoryMode.GENTLE
    await choose(world, 1, "same")
    assert world.places == {} and world.view.story is StoryMode.STANDARD


async def test_open_in_one_channel_asks_first_and_stays_there(world):
    await world.view.children[-1].callback(world.press)
    await choose(world, 1, "open")
    assert world.places == {}
    await world.view.children[0].callback(world.press)
    assert world.places == {20: {"story_mode": "open"}} and world.story is StoryMode.STANDARD


def test_many_channels_fit_on_the_page():
    found = {10**18 + n: {"story_mode": "standard", "picture_level": "standard"} for n in range(200)}
    text = panel._places_text(found)
    assert len(text) <= 1024 and "more" in text


async def test_only_the_owner_of_the_bot_sees_the_limits(world, monkeypatch):
    labels = [getattr(item, "label", "") for item in world.view.children]
    assert "AI limits" not in labels
    monkeypatch.setattr(panel, "is_platform_owner", lambda user: user == 1)
    await world.view.load()
    assert world.view.children[-1].label == "AI limits"
    box = panel._LimitsBox(world.view)
    assert [item.default for item in box.children] == ["3", "12", "60", "200"]
    save = AsyncMock()
    monkeypatch.setattr(panel.limits, "choose", save)
    for item in box.children:
        item._value = "7"
    await box.on_submit(world.press)
    assert save.await_args.args[1] == dict.fromkeys(panel.limits.FIELDS, "7")
    monkeypatch.setattr(panel, "is_platform_owner", lambda _user: False)
    save.reset_mock()
    await box.on_submit(world.press)
    save.assert_not_awaited()

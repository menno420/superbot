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
        press=SimpleNamespace(guild="guild", user="admin"),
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

    async def story_mode(_guild):
        return state.story

    async def picture_level(_guild):
        return state.picture

    monkeypatch.setattr(panel.modes, "story_mode", story_mode)
    monkeypatch.setattr(panel.modes, "picture_level", picture_level)
    state.hidden = []
    monkeypatch.setattr(panel.library, "hidden", AsyncMock(side_effect=lambda _g: list(state.hidden)))
    state.embed, state.view = await panel.open_modes(SimpleNamespace(id=1), 10)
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
    await choose(world, 0, "gentle")
    await choose(world, 1, "bold")
    assert (world.story, world.picture) == (StoryMode.GENTLE, PictureLevel.BOLD)
    chosen = [o.value for s in world.view.children for o in s.options if o.default]
    assert chosen == ["gentle", "bold"]


async def test_open_asks_first(world):
    await choose(world, 0, "open")
    world.save.assert_not_awaited()
    yes, no = world.view.children
    await no.callback(world.press)
    assert world.story is StoryMode.STANDARD
    assert isinstance(world.view.children[0], discord.ui.Select)
    await yes.callback(world.press)
    assert world.story is StoryMode.OPEN


async def test_a_refused_save_says_so_and_changes_nothing(world):
    world.save.side_effect = UnauthorizedSettingsMutationError("no")
    await choose(world, 0, "mature")
    assert "admins" in world.say.await_args.args[1]
    assert world.view.story is StoryMode.STANDARD


async def test_admins_can_remove_a_hidden_story(world, monkeypatch):
    assert len(world.view.children) == 2
    world.hidden = [SimpleNamespace(key="ai5", title="Gore Hall", mode=StoryMode.OPEN)]
    await choose(world, 0, "gentle")
    remove = AsyncMock(side_effect=lambda *_: world.hidden.clear())
    monkeypatch.setattr(panel.library, "remove", remove)
    await choose(world, 2, "ai5")
    remove.assert_not_awaited()
    await world.view.children[0].callback(world.press)
    remove.assert_awaited_once_with(10, "ai5")
    assert len(world.view.children) == 2


async def test_a_hidden_story_that_is_played_stays(world, monkeypatch):
    world.hidden = [SimpleNamespace(key="ai5", title="Gore Hall", mode=StoryMode.OPEN)]
    await choose(world, 0, "gentle")
    monkeypatch.setattr(panel.library, "remove", AsyncMock(
        side_effect=panel.library.LibraryError("Somebody is playing this story.")))
    await choose(world, 2, "ai5")
    await world.view.children[0].callback(world.press)
    assert "playing" in world.say.await_args.args[1]
    assert len(world.view.children) == 3

"""A mode of one channel, and the limits of one server."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services.adventure import limits, modes, places
from services.ai_gateway import PictureLevel, StoryMode


@pytest.fixture
def stored(monkeypatch):
    rows = {}

    async def of_guild(_guild):
        return [{"channel_id": c, "name": n, "value": v} for (c, n), v in rows.items()]

    async def put(_guild, channel, name, value, _actor):
        rows[channel, name] = value

    async def remove(_guild, channel, name):
        rows.pop((channel, name), None)

    async def delete_channel(_guild, channel):
        for key in [key for key in rows if key[0] == channel]:
            del rows[key]

    for name, fake in (("of_guild", of_guild), ("set_channel_mode", put), ("clear_channel_mode", remove), ("delete_channel", delete_channel)):
        monkeypatch.setattr(places.db, name, fake)
    audit = AsyncMock()
    monkeypatch.setattr(places, "emit_audit_action", audit)
    server = {"story_mode": "standard", "picture_level": "standard"}
    monkeypatch.setattr(
        "services.settings_resolution.resolve_value",
        AsyncMock(side_effect=lambda _g, _s, name, _d: server[name]),
    )
    places._places.invalidate(1)
    yield SimpleNamespace(rows=rows, audit=audit, server=server)
    places._places.invalidate(1)


async def test_the_channel_comes_before_the_server(stored):
    await places.choose(1, 20, "story_mode", "open", 5)
    await places.choose(1, 21, "picture_level", "gentle", 5)
    assert await modes.story_mode(1, 20) is StoryMode.OPEN
    assert await modes.picture_level(1, 20) is PictureLevel.STANDARD
    assert await modes.picture_level(1, 21) is PictureLevel.GENTLE
    for elsewhere in (None, 22):
        assert await modes.story_mode(1, elsewhere) is StoryMode.STANDARD
    assert await modes.loosest_story_mode(1) is StoryMode.OPEN
    assert stored.audit.await_count == 2
    stored.server["story_mode"] = "gentle"
    assert await modes.story_mode(1, 20) is StoryMode.OPEN  # its own choice stays
    await places.choose(1, 20, "story_mode", None, 5)
    assert await modes.story_mode(1, 20) is StoryMode.GENTLE


async def test_nonsense_is_never_saved_and_a_deleted_channel_is_forgotten(stored):
    with pytest.raises(ValueError):
        await places.choose(1, 20, "story_mode", "loud", 5)
    assert stored.rows == {}
    await places.choose(1, 20, "story_mode", "open", 5)
    await places.forget(1, 20)
    assert stored.rows == {} and await modes.loosest_story_mode(1) is StoryMode.STANDARD


async def test_unreadable_channels_are_never_read_as_the_server(monkeypatch, stored):
    monkeypatch.setattr(places.db, "of_guild", AsyncMock(side_effect=RuntimeError))
    with pytest.raises(RuntimeError):
        await modes.story_mode(1, 20)
    assert await modes.asked_picture_level(1, 20) is PictureLevel.GENTLE


def test_a_thread_follows_its_channel():
    thread = MagicMock(spec=discord.Thread, id=5, parent_id=20)
    assert places.place_id(thread) == 20
    assert places.place_id(SimpleNamespace(id=7)) == 7
    assert places.place_id(None) is None


@pytest.fixture
def money(monkeypatch):
    state = SimpleNamespace(row=None, put=AsyncMock())
    monkeypatch.setattr(limits.db, "get", AsyncMock(side_effect=lambda _g: state.row))
    monkeypatch.setattr(limits.db, "put", state.put)
    monkeypatch.setattr(limits, "emit_audit_action", AsyncMock())
    monkeypatch.setattr(limits, "is_platform_owner", lambda user: user == 1)
    return state


_NEW = {"stories_a_day": "10", "stories_kept": "20", "texts_per_adventure": "100", "texts_a_day": "0"}


async def test_the_owner_changes_the_limits_and_nobody_else(money):
    with pytest.raises(ValueError, match="owner"):
        await limits.choose(1, _NEW, 2)
    money.put.assert_not_awaited()
    await limits.choose(1, _NEW, 1)
    assert money.put.await_args.kwargs["texts_a_day"] == 0
    money.row = {"stories_a_day": 10, "stories_kept": None, "texts_per_adventure": 100, "texts_a_day": 0}
    found = await limits.of_guild(1)
    assert (found.stories_a_day, found.stories_kept, found.texts_a_day) == (10, 12, 0)


@pytest.mark.parametrize("wrong", ["21", "-1", "many", "", "1.5"])
async def test_a_wrong_number_changes_nothing(money, wrong):
    with pytest.raises(ValueError, match="Stories kept"):
        await limits.choose(1, {**_NEW, "stories_kept": wrong}, 1)
    money.put.assert_not_awaited()

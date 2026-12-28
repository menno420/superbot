"""Word lists on a real database: made, chosen per channel, changed, deleted and undone."""

import asyncio
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core.runtime import guild_config
from services import change_history, command_routing, message_filters, word_lists
from utils import db
from utils.db import pool

pytestmark = pytest.mark.skipif(
    not os.environ.get("REQUIRE_POSTGRES"),
    reason="REQUIRE_POSTGRES unset — real-Postgres test",
)

GUILD, CHANNEL = 1398000000000990051, 1398000000000990052


async def _clear():
    for name in (
        "word_lists",
        "change_history",
        "command_routing_policy",
        "filter_place_values",
    ):
        await pool.execute(f"DELETE FROM {name} WHERE guild_id = $1", (GUILD,))  # noqa: S608
    guild_config._reset_for_tests()


async def test_a_list_lives_and_comes_back_with_its_channels(monkeypatch):
    from core.events import bus

    monkeypatch.setattr(bus, "emit", AsyncMock())
    channel = SimpleNamespace(id=CHANNEL, name="memes", type="text", category_id=None)
    guild = SimpleNamespace(
        id=GUILD, me=None, get_channel={CHANNEL: channel}.get,
        get_member=lambda _i: None, get_role=lambda _i: None,
    )
    member = SimpleNamespace(id=8)

    async def history():
        guild_config._reset_for_tests()  # as after a restart
        return (await change_history.entries(guild))["entries"]

    await db.init()
    try:
        await _clear()
        made = await word_lists.create(
            GUILD, {"name": "Spoilers", "words": ["Ending", "ending", "plot  twist"]}, actor_id=8
        )
        (one,) = await word_lists.lists_of(GUILD)
        assert (one.words, one.enabled, one.action) == (("ending", "plot twist"), False, "remove")
        with pytest.raises(word_lists.WordListError, match="already"):
            await word_lists.create(GUILD, {"name": "SPOILERS"}, actor_id=8)

        place = {"scope_type": "channel", "scope_id": CHANNEL}
        await message_filters.choose(guild, member, **place, choices={one.key: True})
        await message_filters.set_values(guild, member, **place, values={f"{one.key}_action": "staff"})
        assert await message_filters.list_works_in(GUILD, channel, one)

        # Two people add a word in the same moment: both stay.
        await asyncio.gather(
            word_lists.change(GUILD, made, {}, add=["one"], actor_id=8),
            word_lists.change(GUILD, made, {}, add=["two"], actor_id=9),
        )
        assert (await word_lists.get(GUILD, made)).words == ("ending", "one", "plot twist", "two")

        await word_lists.delete(GUILD, made, actor_id=8)
        assert await word_lists.lists_of(GUILD) == ()
        gone, *_, chosen, first = await history()
        assert gone["title"] == "Word list deleted: Spoilers (4 words)"
        assert first["title"] == "Word list made: Spoilers (2 words)"

        await change_history.undo(guild, member, int(gone["id"]))
        guild_config._reset_for_tests()
        (back,) = await word_lists.lists_of(GUILD)
        assert (back.id, len(back.words)) == (made, 4)
        assert await message_filters.list_works_in(GUILD, channel, back)
        action = await message_filters.words_action_in(GUILD, channel, back.action, f"{back.key}_action")
        assert action == "staff"

        # Putting words back when the list changed since asks first, and then does it.
        added = next(e for e in await history() if "added two" in str(e["changes"]))
        await word_lists.change(GUILD, made, {}, add=["three"], actor_id=8)
        with pytest.raises(change_history.ChangedSinceError) as since:
            await change_history.undo(guild, member, int(added["id"]))
        later = next(e for e in await history() if "added three" in str(e["changes"]))
        rows = len(await history())
        await change_history.undo(guild, member, int(added["id"]), seen=since.value.seen)
        assert "two" not in (await word_lists.get(GUILD, made)).words
        entries = await history()
        assert len(entries) == rows + 1 and entries[0]["is_undo"]

        # Somebody saves between the look and the write: nothing is overwritten.
        await word_lists.change(GUILD, made, {"action": "warn"}, actor_id=8)
        warned = (await history())[0]
        real = word_lists.change

        async def beaten(guild_id, list_id, values, **more):
            async with pool.get().acquire() as conn:
                await conn.execute(
                    "UPDATE word_lists SET action = 'staff' WHERE id = $1", made
                )
            return await real(guild_id, list_id, values, **more)

        monkeypatch.setattr(word_lists, "change", beaten)
        with pytest.raises(change_history.ChangedSinceError):
            await change_history.undo(guild, member, int(warned["id"]))
        monkeypatch.setattr(word_lists, "change", real)
        guild_config._reset_for_tests()
        assert (await word_lists.get(GUILD, made)).action == "staff"
        assert len(await history()) == len(entries) + 1

        # Rights that are gone in between stop it too.
        await word_lists.change(GUILD, made, {"member_text": "no"}, actor_id=8)
        newest = (await history())[0]
        with pytest.raises(change_history.UndoError, match="permission"):
            await change_history.undo(guild, member, int(newest["id"]), authorize=lambda: False)
        guild_config._reset_for_tests()
        assert (await word_lists.get(GUILD, made)).member_text == "no"

        await word_lists.delete(GUILD, made, actor_id=8)
        with pytest.raises(change_history.UndoError, match="deleted"):
            await change_history.undo(guild, member, int(later["id"]))
        assert (await command_routing.get_filter_rules(GUILD))[("channel", CHANNEL)]
        await word_lists.create(GUILD, {"name": "Left"}, actor_id=8)
        assert await word_lists.db.delete_for_guild(GUILD) == 1
    finally:
        await _clear()
        await db.close()

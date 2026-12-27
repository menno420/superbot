"""Choosing the channel a feature posts in, from outside Discord."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from core.runtime.subsystem_schema import BindingKind
from services import channel_slots
from services.channel_slots import ChannelSlotError

GUILD_ID = 111
#: Declared by the bot, but for the people who run it.
NOT_FOR_OWNERS = {
    ("ai", "audit_log_channel"),
    ("btd6", "strategy_submission_channel"),
    ("btd6", "version_announce_channel"),
    *(
        ("logging", f"{kind}_channel")
        for kind in ("debug", "info", "warning", "error", "audit")
    ),
}


@pytest.fixture(autouse=True)
def _schemas():
    import importlib
    from pathlib import Path

    for file in Path("disbot/cogs").glob("*/schemas.py"):
        module = importlib.import_module(f"cogs.{file.parent.name}.schemas")
        if hasattr(module, "register_schemas"):
            try:
                module.register_schemas()
            except ValueError:
                pass


def test_every_channel_of_the_bot_is_offered_or_left_out_on_purpose():
    from core.runtime.subsystem_schema import all_schemas

    declared = {
        (key, b.name)
        for key, schema in all_schemas().items()
        for b in schema.bindings
        if b.kind is BindingKind.CHANNEL
    }
    assert set(channel_slots.SLOTS) | NOT_FOR_OWNERS == declared


def _binding(monkeypatch, target_id=None, touched=False):
    when = datetime.now(timezone.utc) if touched else None
    monkeypatch.setattr(
        "core.runtime.bindings.get_binding",
        AsyncMock(return_value=SimpleNamespace(target_id=target_id, last_updated_at=when)),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("target", "touched", "shown"),
    [(5, True, "5"), (None, False, "77"), (None, True, "")],
)
async def test_an_older_choice_shows_until_it_is_emptied(
    monkeypatch, target, touched, shown
):
    _binding(monkeypatch, target, touched)
    monkeypatch.setattr("utils.db.get_setting", AsyncMock(return_value="77"))
    assert await channel_slots._chosen(GUILD_ID, "logging", "mod_channel") == shown


def _place(*, everyone=False, posts=True):
    """A server with one text channel, and who can see and write in it."""
    channel = MagicMock(spec=discord.TextChannel)
    channel.id, channel.name = 9, "staff-log"
    everybody = SimpleNamespace(id=GUILD_ID)
    rights = SimpleNamespace(
        administrator=False,
        view_channel=True,
        send_messages=posts,
        embed_links=True,
    )
    me = SimpleNamespace(id=1, guild_permissions=rights)
    channel.permissions_for = lambda who: (
        rights if who is me else SimpleNamespace(view_channel=everyone)
    )
    channel.overwrites_for = lambda _who: SimpleNamespace(
        view_channel=None if everyone else False,
    )
    channel.overwrites = {}
    guild = SimpleNamespace(
        id=GUILD_ID,
        me=me,
        owner_id=2,
        default_role=everybody,
        unavailable=False,
        get_channel=lambda wanted: channel if wanted == 9 else None,
    )
    channel.guild = guild
    return guild


@pytest.fixture
def saved(monkeypatch):
    pipeline = SimpleNamespace(set_binding=AsyncMock(), clear_binding=AsyncMock())
    monkeypatch.setattr(
        "services.binding_mutation.BindingMutationPipeline", lambda: pipeline
    )
    monkeypatch.setattr(
        "services.server_logging.log_staff_roles", AsyncMock(return_value=[])
    )
    return pipeline


@pytest.mark.asyncio
async def test_a_private_channel_is_saved_through_the_pipeline(saved):
    guild, member = _place(), SimpleNamespace(id=2)
    await channel_slots.choose(guild, "logging", "mod_channel", 9, member)
    saved.set_binding.assert_awaited_once_with(
        guild, "logging", "mod_channel", BindingKind.CHANNEL, 9, member
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("place", "feature", "slot", "channel", "words"),
    [
        ({"everyone": True}, "logging", "mod_channel", 9, "only your staff"),
        ({"posts": False}, "logging", "mod_channel", 9, "can not post in #staff-log"),
        ({"posts": False}, "xp", "announce_channel", 9, "can not post in #staff-log"),
        ({}, "logging", "mod_channel", 10, "still there"),
        ({}, "logging", "error_channel", 9, "can not be chosen here"),
        ({}, "nothing", "mod_channel", 9, "can not be chosen here"),
    ],
)
async def test_what_can_not_work_is_refused_before_saving(
    saved, place, feature, slot, channel, words
):
    with pytest.raises(ChannelSlotError, match=words):
        await channel_slots.choose(
            _place(**place), feature, slot, channel, SimpleNamespace(id=2)
        )
    saved.set_binding.assert_not_awaited()


@pytest.mark.asyncio
async def test_level_ups_may_go_to_a_channel_everyone_reads(saved):
    guild = _place(everyone=True)
    await channel_slots.choose(guild, "xp", "announce_channel", 9, SimpleNamespace(id=2))
    saved.set_binding.assert_awaited_once()


@pytest.mark.asyncio
async def test_emptying_never_brings_an_older_choice_back(saved, monkeypatch):
    monkeypatch.setattr("utils.db.get_setting", AsyncMock(return_value="77"))
    args = (_place(), "xp", "announce_channel", None, SimpleNamespace(id=2))
    with pytest.raises(ChannelSlotError, match="only be replaced"):
        await channel_slots.choose(*args)
    saved.clear_binding.assert_not_awaited()
    monkeypatch.setattr("utils.db.get_setting", AsyncMock(return_value=""))
    await channel_slots.choose(*args)
    saved.clear_binding.assert_awaited_once()

"""Where the automatic filters work: threads, edits, and one choice per channel.

The real policy, decision and detector run here. Only Discord and the database are
stood in for.
"""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from cogs.automod import listener
from cogs.automod_cog import AutomodStage
from core.runtime import message_pipeline
from services import command_routing, message_filters, moderation_service, own_invites
from services.automod_config import AutomodPolicy

INVITE = "come here discord.gg/abcdef"


def _channel(channel_id: int, category_id: int | None = None) -> MagicMock:
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = channel_id
    channel.category_id = category_id
    channel.name = f"channel-{channel_id}"
    channel.mention = f"<#{channel_id}>"
    return channel


def _thread(thread_id: int, parent: MagicMock) -> MagicMock:
    thread = MagicMock(spec=discord.Thread)
    thread.id = thread_id
    thread.parent_id = parent.id
    thread.parent = parent
    thread.name = f"thread-{thread_id}"
    thread.mention = f"<#{thread_id}>"
    return thread


def _message(content: str, channel: MagicMock, message_id: int = 555) -> MagicMock:
    message = MagicMock()
    message.id = message_id
    message.content = content
    message.guild = MagicMock(id=1)
    channel.send = AsyncMock()
    message.channel = channel
    message.author = MagicMock(spec=discord.Member)
    message.author.id = 200
    message.author.bot = False
    message.author.roles = []
    message.mentions = []
    message.role_mentions = []
    message.mention_everyone = False
    message.attachments = []
    return message


@pytest.fixture(autouse=True)
def choices(monkeypatch):
    """The choices for one channel or category, as they would come from the database."""
    rules: dict = {}
    monkeypatch.setattr(
        command_routing, "get_filter_rules", AsyncMock(return_value=rules)
    )
    return rules


@pytest.fixture
def acted(monkeypatch):
    """The messages that were removed."""
    removed: list[int] = []

    async def auto_delete(message, **_kwargs):
        removed.append(message.id)
        return True

    monkeypatch.setattr(moderation_service, "auto_delete", auto_delete)
    monkeypatch.setattr(moderation_service, "warn", AsyncMock())
    monkeypatch.setattr(listener, "_emit", AsyncMock())
    return removed


async def _edit(payload) -> None:
    before = message_pipeline.stages_snapshot()
    message_pipeline.clear()
    try:
        message_pipeline.register(AutomodStage())
        await message_pipeline.dispatch_edit(MagicMock(), payload)
    finally:
        message_pipeline.clear()
        for stage in before:
            message_pipeline.register(stage)


def _policy(monkeypatch, **fields) -> None:
    policy = AutomodPolicy(enabled=True, **fields)
    monkeypatch.setattr(
        listener.automod_config, "load_policy", AsyncMock(return_value=policy)
    )


@pytest.mark.asyncio
async def test_a_message_that_can_not_be_removed_is_a_message_like_any_other(monkeypatch, acted):
    _policy(monkeypatch, invites_enabled=True)
    monkeypatch.setattr(moderation_service, "auto_delete", AsyncMock(return_value=False))
    result = await listener.process_message(MagicMock(), _message(INVITE, _channel(100)))
    assert not result.deleted and not result.short_circuit
    moderation_service.warn.assert_not_awaited()


@pytest.mark.asyncio
async def test_links_to_this_server_stay_only_where_somebody_allowed_them(
    monkeypatch, acted, choices
):
    _policy(monkeypatch, invites_enabled=True)
    choices[("channel", 100)] = {"filter:own_invites": False}
    own_invites.reset_for_tests()
    bot = MagicMock()
    leads_to = {"home": 1, "away": 2}
    bot.fetch_invite = AsyncMock(
        side_effect=lambda code, **_: SimpleNamespace(guild=SimpleNamespace(id=leads_to[code]))
    )
    said = [
        (100, "come discord.gg/home", 1),
        (100, "come discord.gg/away", 2),
        (100, "discord.gg/home and discord.gg/away", 3),
        (101, "come discord.gg/home", 4),
    ]
    for channel, text, number in said:
        await listener.process_message(bot, _message(text, _channel(channel), number))
    assert acted == [2, 3, 4]
    # Asked once per link, and not at all where nobody made a choice.
    assert [c.args[0] for c in bot.fetch_invite.await_args_list] == ["home", "away"]


@pytest.mark.asyncio
async def test_a_skipped_channel_is_not_filtered(monkeypatch, acted):
    _policy(monkeypatch, invites_enabled=True, exempt_channel_ids=frozenset({100}))
    await listener.process_message(MagicMock(), _message(INVITE, _channel(100)))
    await listener.process_message(MagicMock(), _message(INVITE, _channel(101), 556))
    assert acted == [556]


@pytest.mark.asyncio
async def test_a_thread_in_a_skipped_channel_is_not_filtered(monkeypatch, acted):
    _policy(monkeypatch, invites_enabled=True, exempt_channel_ids=frozenset({100}))
    thread = _thread(9000, _channel(100))
    await listener.process_message(MagicMock(), _message(INVITE, thread))
    assert acted == []


@pytest.mark.asyncio
async def test_an_edited_message_is_looked_at_again(monkeypatch, acted):
    _policy(monkeypatch, invites_enabled=True)
    channel = _channel(100)
    payload = SimpleNamespace(
        guild_id=1,
        message=_message(INVITE, channel),
        cached_message=_message("hello", channel),
    )
    await _edit(payload)
    assert acted == [555]


@pytest.mark.asyncio
async def test_a_choice_for_one_channel_beats_the_server(monkeypatch, acted, choices):
    _policy(monkeypatch, invites_enabled=True, caps_enabled=False)
    choices[("channel", 100)] = {"filter:invites": False, "filter:caps": True}
    partners = _channel(100)
    await listener.process_message(MagicMock(), _message(INVITE, partners, 1))
    await listener.process_message(MagicMock(), _message("LOUD " * 5, partners, 2))
    await listener.process_message(MagicMock(), _message(INVITE, _channel(101), 3))
    await listener.process_message(MagicMock(), _message("LOUD " * 5, _channel(101), 4))
    assert acted == [2, 3]


@pytest.mark.asyncio
async def test_the_main_switch_stops_a_choice_for_a_channel_too(
    monkeypatch, acted, choices
):
    monkeypatch.setattr(
        listener.automod_config, "load_policy", AsyncMock(return_value=AutomodPolicy())
    )
    choices[("channel", 100)] = {"filter:invites": True}
    await listener.process_message(MagicMock(), _message(INVITE, _channel(100)))
    assert acted == []


@pytest.mark.asyncio
async def test_choices_that_can_not_be_read_remove_nothing(monkeypatch, acted):
    _policy(monkeypatch, invites_enabled=True)
    monkeypatch.setattr(
        command_routing, "get_filter_rules", AsyncMock(side_effect=RuntimeError("db"))
    )
    await listener.process_message(MagicMock(), _message(INVITE, _channel(100)))
    assert acted == []


@pytest.mark.asyncio
async def test_messages_where_the_filter_is_off_do_not_count_elsewhere(
    monkeypatch, acted, choices
):
    """Two filters look at several channels. A channel where they are off is outside."""
    from services import automod_service

    automod_service.default_tracker().reset()
    _policy(
        monkeypatch, cross_channel_spam_enabled=True, cross_channel_spam_count=2
    )
    choices[("channel", 100)] = {"filter:cross_channel": False}
    for number, place in enumerate((100, 100, 100, 101), start=1):
        await listener.process_message(
            MagicMock(), _message("hello", _channel(place), number)
        )
    assert acted == []
    await listener.process_message(MagicMock(), _message("hi", _channel(102), 5))
    assert acted == [5]
    automod_service.default_tracker().reset()


@pytest.mark.asyncio
async def test_an_edit_is_not_one_more_message(monkeypatch, acted):
    _policy(monkeypatch, spam_enabled=True, spam_count=2, duplicate_enabled=True)
    channel = _channel(100)
    for text in ("a", "b", "c", "d"):
        await _edit(
            SimpleNamespace(
                guild_id=1,
                message=_message(text, channel),
                cached_message=_message("x", channel),
            )
        )
    assert acted == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("minutes_ago", "looked_at"), [(None, False), (0, True), (60, False)]
)
async def test_a_link_preview_on_a_forgotten_message_is_no_edit(
    monkeypatch, acted, minutes_ago, looked_at
):
    """After a restart the bot does not know what a message said before."""
    _policy(monkeypatch, invites_enabled=True)
    message = _message(INVITE, _channel(100))
    message.edited_at = (
        None
        if minutes_ago is None
        else discord.utils.utcnow() - timedelta(minutes=minutes_ago)
    )
    await _edit(SimpleNamespace(guild_id=1, message=message, cached_message=None))
    assert bool(acted) is looked_at


@pytest.mark.asyncio
@pytest.mark.parametrize("skip", [True, False])
@pytest.mark.parametrize("tier", ["user", "moderator"])
async def test_staff_are_left_alone_only_when_the_server_says_so(
    monkeypatch, acted, skip, tier
):
    _policy(monkeypatch, invites_enabled=True)
    monkeypatch.setattr(
        "services.settings_resolution.resolve_value", AsyncMock(return_value=skip)
    )
    monkeypatch.setattr("governance.resolve_member_tier", AsyncMock(return_value=tier))
    await listener.process_message(MagicMock(), _message(INVITE, _channel(100)))
    assert acted == ([] if skip and tier == "moderator" else [555])


def test_every_filter_that_counts_is_left_out_for_an_edit():
    everything = AutomodPolicy(
        **{f.setting: True for f in message_filters.FILTERS if f.feature == "automod"}
    )
    left = message_filters.without_counting(everything)
    assert (left.invites_enabled, left.caps_enabled, left.mentions_enabled) == (
        True,
        True,
        True,
    )
    assert not (
        left.spam_enabled or left.duplicate_enabled or left.cross_channel_spam_enabled
    )

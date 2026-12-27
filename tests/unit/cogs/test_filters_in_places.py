"""Where the automatic filters work: threads, edits, and one choice per channel.

The real policy, decision and detector run here. Only Discord and the database are
stood in for.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from cogs.automod import listener
from cogs.automod_cog import Automod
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


@pytest.fixture
def acted(monkeypatch):
    """The messages that were removed."""
    removed: list[int] = []

    async def auto_delete(message, **_kwargs):
        removed.append(message.id)
        return True

    monkeypatch.setattr(listener.moderation_service, "auto_delete", auto_delete)
    monkeypatch.setattr(listener.moderation_service, "warn", AsyncMock())
    monkeypatch.setattr(listener, "_emit", AsyncMock())
    return removed


def _policy(monkeypatch, **fields) -> None:
    policy = AutomodPolicy(enabled=True, **fields)
    monkeypatch.setattr(
        listener.automod_config, "load_policy", AsyncMock(return_value=policy)
    )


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
    looks_again = getattr(Automod(MagicMock()), "on_raw_message_edit", None)
    assert looks_again is not None, "nothing listens to edited messages"
    await looks_again(payload)
    assert acted == [555]

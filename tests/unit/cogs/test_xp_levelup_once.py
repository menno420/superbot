"""Level-up messages post ONCE, by default in the economy log (owner, 2026-12-21).

Before: the announcement went to the level-up channel (or the chat channel
when unset) and ``post_log_embed`` sent a second copy to the economy log, so
a level-up channel pointed at the economy log showed every level-up twice.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from cogs.xp import listener


def _channel(cid: int):
    return SimpleNamespace(id=cid, send=AsyncMock())


def _setup(monkeypatch, *, log_id: int | None, channels: dict[int, object]):
    from core.runtime import config_arbitration

    monkeypatch.setattr(
        config_arbitration,
        "get_economy_log_channel",
        AsyncMock(return_value=SimpleNamespace(value=log_id)),
    )
    monkeypatch.setattr(listener, "_apply_xp_threshold_roles", AsyncMock())
    monkeypatch.setattr("services.score_service.hidden_members", AsyncMock(return_value=set()))
    monkeypatch.setattr("services.member_menu.storage.get_preference", AsyncMock(return_value=None))
    guild = SimpleNamespace(id=1, get_channel=lambda cid: channels.get(cid))
    chat = _channel(99)
    message = SimpleNamespace(
        guild=guild,
        channel=chat,
        author=SimpleNamespace(id=42, mention="@Kaze", joined_at=datetime(2026, 12, 31, tzinfo=timezone.utc)),
        bot=SimpleNamespace(),
    )
    return message, chat


async def _announce(message, announce_channel: str) -> None:
    await listener.announce_level_up(
        bot=message.bot,
        joined_at=message.author.joined_at,
        message=message,
        new_xp=781,
        new_level=4,
        announce_channel=announce_channel,
    )


def _sent(*channels) -> int:
    return sum(ch.send.await_count for ch in channels)


@pytest.mark.asyncio
async def test_unset_level_up_channel_posts_once_in_the_economy_log(monkeypatch):
    log = _channel(10)
    message, chat = _setup(monkeypatch, log_id=10, channels={10: log})
    await _announce(message, "")
    assert log.send.await_count == 1
    chat.send.assert_not_called()
    embed = log.send.await_args.kwargs["embed"]
    assert "Level 4" in embed.description and "781" in embed.description


@pytest.mark.asyncio
async def test_level_up_channel_set_to_the_economy_log_posts_once(monkeypatch):
    log = _channel(10)
    message, chat = _setup(monkeypatch, log_id=10, channels={10: log})
    await _announce(message, "10")
    assert _sent(log, chat) == 1
    assert log.send.await_count == 1


@pytest.mark.asyncio
async def test_own_level_up_channel_wins_and_the_log_gets_no_copy(monkeypatch):
    log, ups = _channel(10), _channel(20)
    message, chat = _setup(monkeypatch, log_id=10, channels={10: log, 20: ups})
    await _announce(message, "20")
    assert ups.send.await_count == 1
    log.send.assert_not_called()
    chat.send.assert_not_called()


@pytest.mark.asyncio
async def test_deleted_level_up_channel_falls_back_to_the_log(monkeypatch):
    log = _channel(10)
    message, chat = _setup(monkeypatch, log_id=10, channels={10: log})
    await _announce(message, "555")
    assert log.send.await_count == 1
    chat.send.assert_not_called()


@pytest.mark.asyncio
async def test_no_channels_set_at_all_uses_the_chat_channel(monkeypatch):
    message, chat = _setup(monkeypatch, log_id=None, channels={})
    await _announce(message, "")
    assert chat.send.await_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("fail", [False, True])
async def test_hidden_or_unavailable_keeps_roles_without_post(monkeypatch, fail):
    message, chat = _setup(monkeypatch, log_id=None, channels={})
    hidden = AsyncMock(return_value={42}, side_effect=RuntimeError if fail else None)
    monkeypatch.setattr("services.score_service.hidden_members", hidden)
    await _announce(message, "")
    hidden.assert_awaited_once_with(1, "xp")
    chat.send.assert_not_called()
    listener._apply_xp_threshold_roles.assert_awaited_once_with(message, 4, message.bot, message.author.joined_at, None)


@pytest.mark.asyncio
async def test_quiet_level_posts_keep_threshold_roles(monkeypatch):
    message, chat = _setup(monkeypatch, log_id=None, channels={})
    monkeypatch.setattr("services.member_menu.storage.get_preference", AsyncMock(return_value={"value": "quiet"}))
    await _announce(message, "")
    chat.send.assert_not_called()
    listener._apply_xp_threshold_roles.assert_awaited_once_with(message, 4, message.bot, message.author.joined_at, None)


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [asyncio.TimeoutError, OSError])
async def test_uncertain_announcement_never_reposts_or_skips_earned_roles(monkeypatch, failure):
    message, chat = _setup(monkeypatch, log_id=None, channels={})
    chat.send.side_effect = failure
    await _announce(message, "")
    chat.send.assert_awaited_once()
    listener._apply_xp_threshold_roles.assert_awaited_once_with(message, 4, message.bot, message.author.joined_at, None)

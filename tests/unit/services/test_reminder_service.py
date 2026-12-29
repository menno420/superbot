"""Reminders go out once, survive a restart, and ping only who asked."""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services import reminder_service as service

NOW = datetime.now(tz=timezone.utc)


def _row(**changes):
    return {
        "guild_id": 1,
        "channel_id": 2,
        "user_id": 3,
        # A long test run may have collected this module over five minutes ago.
        "due_at": datetime.now(tz=timezone.utc),
        "message": "@everyone wake up",
        **changes,
    }


def _bot(channel, user=None):
    return SimpleNamespace(
        get_channel=lambda _id: channel,
        get_user=lambda _id: user,
        fetch_user=AsyncMock(return_value=user),
    )


async def _send(monkeypatch, bot, *rows):
    monkeypatch.setattr(
        service.reminders, "take_due", AsyncMock(side_effect=[[row] for row in rows] + [[]])
    )
    return await service.send_due(bot)


def _channel(kind=discord.TextChannel):
    channel = MagicMock(spec=kind, id=2, send=AsyncMock())
    channel.guild.id = 1
    channel.guild.get_member.return_value.id = 3
    channel.permissions_for.return_value = discord.Permissions(
        view_channel=True, send_messages=True, send_messages_in_threads=True
    )
    return channel


@pytest.mark.parametrize("reason", ["left", "hidden", "read_only", "other_server", "bot_denied"])
async def test_changed_access_uses_only_the_requesters_dm(monkeypatch, reason):
    channel = _channel()
    if reason == "left":
        channel.guild.get_member.return_value = None
    elif reason == "hidden":
        channel.permissions_for.return_value.view_channel = False
    elif reason == "read_only":
        channel.permissions_for.return_value.send_messages = False
    elif reason == "other_server":
        channel.guild.id = 4
    else:
        channel.send.side_effect = discord.Forbidden(MagicMock(status=403), "no")
    user = SimpleNamespace(send=AsyncMock())
    bot = _bot(channel, user)
    bot.get_user = MagicMock(return_value=user)
    assert await _send(monkeypatch, bot, _row()) == 1
    bot.get_user.assert_called_once_with(3)
    user.send.assert_awaited_once()
    if reason != "bot_denied":
        channel.send.assert_not_awaited()


@pytest.mark.parametrize("joined", [True, False])
async def test_private_thread_checks_membership_at_delivery(monkeypatch, joined):
    channel = _channel(discord.Thread)
    channel.is_private.return_value = True
    channel.members = [SimpleNamespace(id=3)] if joined else []
    channel.permissions_for.return_value.send_messages = False
    user = SimpleNamespace(send=AsyncMock())
    assert await _send(monkeypatch, _bot(channel, user), _row()) == 1
    assert channel.send.await_count == int(joined)
    assert user.send.await_count == int(not joined)


async def test_a_reminder_pings_only_the_one_who_asked(monkeypatch):
    channel = _channel()
    assert await _send(monkeypatch, _bot(channel), _row()) == 1
    allowed = channel.send.await_args.kwargs["allowed_mentions"]
    assert allowed.everyone is False
    assert allowed.roles is False
    assert [user.id for user in allowed.users] == [3]
    assert "this was for" not in channel.send.await_args.args[0]


async def test_a_late_reminder_says_when_it_was_for(monkeypatch):
    channel = _channel()
    await _send(monkeypatch, _bot(channel), _row(due_at=NOW - timedelta(hours=2)))
    assert "this was for <t:" in channel.send.await_args.args[0]


async def test_without_its_channel_it_comes_in_private(monkeypatch):
    user = SimpleNamespace(send=AsyncMock())
    assert await _send(monkeypatch, _bot(None, user), _row()) == 1
    user.send.assert_awaited_once()


async def test_one_that_cannot_arrive_does_not_stop_the_next(monkeypatch):
    gone = discord.HTTPException(MagicMock(status=403), "no")
    user = SimpleNamespace(send=AsyncMock(side_effect=[gone, None]))
    assert await _send(monkeypatch, _bot(None, user), _row(), _row()) == 1


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs a real Postgres")
async def test_kept_taken_once_and_limited_on_a_real_database():
    from utils import db
    from utils.db import pool, reminders

    await db.init()
    await pool.execute("DELETE FROM reminders", ())
    ask = {"guild_id": 1, "channel_id": 2, "user_id": 3, "message": "tea"}
    for _ in range(service.MAX_WAITING):
        await service.remember(minutes=1, **ask)
    with pytest.raises(service.ReminderError, match="waiting already"):
        await service.remember(minutes=1, **ask)
    assert await reminders.take_due(NOW, most=50) == []
    later = NOW + timedelta(minutes=5)
    assert len(await reminders.take_due(later, most=50)) == service.MAX_WAITING
    assert await reminders.take_due(later, most=50) == []


@pytest.mark.parametrize("failure", [asyncio.CancelledError, ConnectionError])
async def test_interruption_does_not_consume_the_rest_of_the_queue(monkeypatch, failure):
    pending = [_row(reminder_id=i) for i in range(3)]

    async def take(now, *, most):
        batch = pending[:most]
        del pending[:most]
        return batch

    monkeypatch.setattr(service.reminders, "take_due", take)
    user = SimpleNamespace(send=AsyncMock(side_effect=failure()))
    with pytest.raises(failure):
        await service.send_due(_bot(None, user))
    assert [row["reminder_id"] for row in pending] == [1, 2]
    user.send = AsyncMock()
    assert await service.send_due(_bot(None, user)) == 2
    assert await service.send_due(_bot(None, user)) == 0
    assert user.send.await_count == 2

"""Reminders: kept in the database, so an update of the bot does not lose them."""

from __future__ import annotations

import contextlib
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import discord

from core.runtime import guild_resources, usage
from utils.db import reminders

logger = logging.getLogger("bot.services.reminder_service")

MAX_MINUTES = 365 * 24 * 60
MAX_WAITING = 25
MAX_CHARS = 1_000
_LATE = timedelta(minutes=5)
_AT_ONCE = 50


class ReminderError(ValueError):
    """Why a reminder was not set, in words for the member."""


async def remember(
    *,
    guild_id: int | None,
    channel_id: int,
    user_id: int,
    minutes: int,
    message: str,
) -> datetime:
    """Set a reminder; returns when it goes out."""
    if not 1 <= minutes <= MAX_MINUTES:
        raise ReminderError("Pick a number of minutes from 1 up to a year.")
    message = message.strip()
    if not message or len(message) > MAX_CHARS:
        raise ReminderError(f"Write what to remind you of, up to {MAX_CHARS} letters.")
    due = datetime.now(tz=timezone.utc) + timedelta(minutes=minutes)
    if not await reminders.add(
        guild_id, channel_id, user_id, due, message, most=MAX_WAITING
    ):
        raise ReminderError(
            f"You have {MAX_WAITING} reminders waiting already. "
            "You can set a new one when one of them has gone out.",
        )
    return due


def _text(row: dict[str, Any], now: datetime) -> str:
    late = ""
    if now - row["due_at"] > _LATE:
        late = f" (this was for <t:{int(row['due_at'].timestamp())}:R>)"
    return f"⏰ <@{row['user_id']}> — Reminder: {row['message']}{late}"


def _can_post_here(channel: Any, row: dict[str, Any]) -> bool:
    """A scheduled reminder must still have a channel the requester can use."""
    if not isinstance(channel, (discord.abc.GuildChannel, discord.Thread)):
        return False
    if channel.guild.id != row["guild_id"]:
        return False
    member = guild_resources.resolve_member(channel.guild, row["user_id"])
    if member is None:
        return False
    if isinstance(channel, discord.Thread):
        if channel.parent is None:
            return False
        if channel.is_private() and not any(m.id == member.id for m in channel.members):
            return False
        perms = channel.permissions_for(member)
        return perms.view_channel and perms.send_messages_in_threads
    perms = channel.permissions_for(member)
    return perms.view_channel and perms.send_messages


async def _deliver(bot: discord.Client, row: dict[str, Any], now: datetime) -> bool:
    """In the channel it was asked in; when that is gone, in a private message."""
    text = _text(row, now)
    only_them = discord.AllowedMentions(
        everyone=False,
        roles=False,
        users=[discord.Object(row["user_id"])],
    )
    channel = bot.get_channel(row["channel_id"])
    if isinstance(channel, discord.abc.Messageable) and _can_post_here(channel, row):
        with contextlib.suppress(discord.HTTPException):
            await channel.send(text, allowed_mentions=only_them)
            return True
    try:
        user = bot.get_user(row["user_id"]) or await bot.fetch_user(row["user_id"])
        await user.send(text, allowed_mentions=only_them)
    except discord.HTTPException as exc:
        logger.info("reminder not delivered: %s", type(exc).__name__)
        return False
    return True


async def send_due(bot: discord.Client) -> int:
    """Send every reminder whose time has come. Returns how many arrived."""
    now = datetime.now(tz=timezone.utc)
    sent = 0
    # Claim only the send we are about to attempt. A cancelled worker can
    # lose that attempt, but leaves every later reminder for the next tick.
    for _ in range(_AT_ONCE):
        rows = await reminders.take_due(now, most=1)
        if not rows:
            break
        row = rows[0]
        with usage.scheduled(
            "reminder.deliver", row.get("guild_id"), claim=row.get("reminder_id")
        ) as observed:
            if await _deliver(bot, row, now):
                sent += 1
            else:
                observed.outcome = "unavailable"
    return sent


__all__ = ["MAX_MINUTES", "MAX_WAITING", "ReminderError", "remember", "send_due"]

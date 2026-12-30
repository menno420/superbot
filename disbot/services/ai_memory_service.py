"""Discord-aware chat-memory orchestration.

Sits between :mod:`services.ai_conversation_service` (pure in-process
buffer) and the central natural-language stage. Owns:

* Reading the per-guild memory settings (window minutes, channel-scan
  enabled).
* The fallback path that scans recent Discord history via
  ``TextChannel.history()`` and seeds the buffer when the cache holds
  fewer turns than the configured window requires.

The conversation service stays Discord-free; this module is the only
seam that talks to ``discord.TextChannel``. Keeping the split means
unit tests for the buffer never need a mocked Discord client.

Privacy: the scan reads message bodies that the bot has the
``read_message_history`` permission for, but it never persists them.
Everything goes into the in-process buffer, which is dropped on
restart and on ``forget_guild`` / ``forget_channel``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime
from typing import Any

import discord

from services import ai_conversation_service, ai_pictures
from utils.db.settings import get_setting, set_setting
from utils.settings_keys import (
    AI_MEMORY_CHANNEL_SCAN_ENABLED,
    AI_MEMORY_FORGOTTEN,
    AI_MEMORY_WINDOW_MINUTES,
)

logger = logging.getLogger("bot.services.ai_memory")


# Hard ceiling on a single channel-scan fetch. The Discord history
# call is rate-limited; we cap so a single chatty channel can't
# bloat one reply path. 30 covers ~ 2h of moderate activity.
_SCAN_LIMIT: int = 30

# Upper bound on how many recent turns we hand the prompt assembler,
# independent of the configured window. The per-channel buffer holds up
# to 200 turns; on a busy channel a wide window would otherwise dump all
# of them into a single request, inflating cost and risking truncation
# of the actual question. The most recent N turns carry the conversational
# context that matters; older turns add noise.
_MAX_PROMPT_TURNS: int = 40

# The list of cleared channels is one stored value per server, so changes take turns.
_FORGET_LOCK = asyncio.Lock()

# How many cleared channels are kept for one server; the oldest go first.
_MAX_FORGOTTEN: int = 500

# The model always sees this many recent messages, its own answers included, also
# with the memory window off. With only three, one follow-up question pushed its
# earlier answer out of sight, and it could not say who had said it.
PROMPT_FLOOR_TURNS: int = 10

# Validated window choices — mirrors the SettingSpec in
# ``cogs/ai/schemas.py``. Anything else from the DB is treated as
# disabled.
_ALLOWED_WINDOWS: frozenset[int] = frozenset({0, 15, 30, 60, 120})


async def read_memory_settings(guild_id: int) -> tuple[int, bool]:
    """Read ``(window_minutes, channel_scan_enabled)`` for a guild.

    Returns the safe defaults ``(0, False)`` for unknown / unset rows
    and clamps the window to :data:`_ALLOWED_WINDOWS`.
    """
    raw_window = await get_setting(guild_id, AI_MEMORY_WINDOW_MINUTES, default="0")
    raw_scan = await get_setting(
        guild_id,
        AI_MEMORY_CHANNEL_SCAN_ENABLED,
        default="False",
    )
    try:
        window = int(raw_window)
    except (TypeError, ValueError):
        window = 0
    if window not in _ALLOWED_WINDOWS:
        window = 0
    scan_enabled = str(raw_scan).strip().lower() in {"true", "1", "yes", "on"}
    return window, scan_enabled


def can_read_history(message: Any) -> bool:
    """The bot and asker must both be able to read earlier messages here."""
    return can_read_channel(message, history=True)


def can_read_channel(message: Any, *, history: bool) -> bool:
    """Direct uploads still require current channel access for both parties."""
    from core.runtime.guild_resources import resolve_member

    try:
        if getattr(message.guild, "unavailable", False) is True:
            return False
        # The incoming message proves the author could participate. Thread
        # member lists are partial, but the bot must still be in the thread.
        if (
            isinstance(message.channel, discord.Thread)
            and message.channel.is_private()
            and message.channel.me is None
        ):
            return False
        asker = resolve_member(message.guild, message.author.id)
        if asker is None or asker.id != message.author.id:
            return False
        for member in (asker, message.guild.me):
            if member is None:
                return False
            rights = message.channel.permissions_for(member)
            if rights.view_channel is not True or (
                history and rights.read_message_history is not True
            ):
                return False
        return True
    except Exception:  # noqa: BLE001 — no context on unavailable permissions
        return False


async def gather_recent_turns(
    *,
    guild_id: int,
    channel_id: int,
    channel: Any = None,
    bot_user_id: int | None = None,
    message_id: int | None = None,
) -> list[ai_conversation_service.ConversationTurn]:
    """Get the recent turns the AI stage should see, with fallback scan.

    1. Reads the per-guild settings.
    2. Asks the conversation service for turns within the window
       (always at least :data:`PROMPT_FLOOR_TURNS`, when there are that many).
    3. If the buffer is short and ``channel_scan_enabled=True`` and a
       ``channel`` is provided, scans Discord history and re-asks.

    The scan is best-effort — if the channel object lacks history()
    or raises (missing permission, network error), the helper logs at
    debug level and returns whatever the buffer already had.
    ``message_id`` is the question being answered: it is not its own history.
    """
    window, scan_enabled = await read_memory_settings(guild_id)
    turns = ai_conversation_service.recent_turns(
        guild_id,
        channel_id,
        window_minutes=window,
        min_floor=PROMPT_FLOOR_TURNS,
        limit=_MAX_PROMPT_TURNS,
        before_id=message_id if isinstance(message_id, int) else None,
    )
    # Decide whether the buffer is short enough to warrant a scan.
    # We only scan when the operator has opted in AND the buffer
    # really does hold fewer than the floor. (Empty buffers are the
    # obvious case; the "buffer < min_floor on a non-trivial window"
    # case also qualifies because the floor's purpose is exactly to
    # not return zero context.)
    if (
        scan_enabled
        and channel is not None
        and len(turns) < ai_conversation_service.MIN_FLOOR_TURNS
    ):
        try:
            await _seed_from_history(
                guild_id=guild_id,
                channel_id=channel_id,
                channel=channel,
                bot_user_id=bot_user_id,
                message_id=message_id,
            )
        except Exception as exc:  # noqa: BLE001 — best-effort fallback
            logger.debug(
                "ai_memory: channel scan failed for guild=%s channel=%s: %s",
                guild_id,
                channel_id,
                exc,
            )
        # Re-read after the seed.
        turns = ai_conversation_service.recent_turns(
            guild_id,
            channel_id,
            window_minutes=window,
            min_floor=PROMPT_FLOOR_TURNS,
            limit=_MAX_PROMPT_TURNS,
            before_id=message_id if isinstance(message_id, int) else None,
        )
    return turns


async def _seed_from_history(
    *,
    guild_id: int,
    channel_id: int,
    channel: Any,
    bot_user_id: int | None,
    message_id: int | None = None,
) -> int:
    """Scan recent channel history and populate the in-process buffer.

    Returns the count of turns found. What is already remembered is not added
    twice, and nothing from before ``!ai forget`` comes back. Skips system messages and
    empty bodies; classifies the bot's own messages as ``role='assistant'``
    when ``bot_user_id`` is known.
    """
    if (
        getattr(channel, "id", channel_id) != channel_id
        or getattr(getattr(channel, "guild", None), "id", guild_id) != guild_id
    ):
        return 0
    history_fn = getattr(channel, "history", None)
    if history_fn is None:
        return 0
    # Fetch the MOST RECENT messages. ``history(limit=N)`` defaults to
    # newest-first; passing ``oldest_first=True`` with no before/after
    # anchor instead paginates FORWARD from the channel's very beginning
    # and returns its OLDEST N messages — the bug that made the scan seed
    # ancient history (e.g. the channel's first posts) instead of the
    # messages from just before the restart. Collect newest-first, then
    # reverse so the buffer ends up oldest->newest like live appends.
    from utils.player_privacy import REDACTED_KEY, redact_player_keys

    with ai_conversation_service.watch_history(guild_id, channel_id) as fresh:
        recent_messages = [msg async for msg in history_fn(limit=_SCAN_LIMIT)]
        # A clear may still be writing its cutoff after dropping the buffer.
        # Discord I/O remains outside the settings lock.
        async with _FORGET_LOCK:
            forgotten_at = (await _read_forgotten(guild_id)).get(str(channel_id), 0.0)
        # An edit or deletion during either await invalidates this snapshot.
        # Keep the remaining path synchronous through merge.
        if not fresh():
            return 0
    recent_messages.reverse()
    found: list[ai_conversation_service.ConversationTurn] = []
    for msg in recent_messages:
        mid = getattr(msg, "id", None)
        if isinstance(mid, int) and isinstance(message_id, int) and mid >= message_id:
            continue
        if getattr(msg, "webhook_id", None) or (
            callable(getattr(msg, "is_system", None)) and msg.is_system()
        ):
            continue
        author = getattr(msg, "author", None)
        author_id = getattr(author, "id", None)
        if getattr(author, "bot", False) and author_id != bot_user_id:
            continue
        body = (getattr(msg, "content", "") or "").strip()
        if not body or author_id is None or REDACTED_KEY in redact_player_keys(body):
            continue
        # Discard messages that look like commands so the cache doesn't
        # treat operator prefixes as conversation context.
        if body.startswith("!") or body.startswith("/"):
            continue
        role = "assistant" if (bot_user_id and author_id == bot_user_id) else "user"
        ts = getattr(getattr(msg, "created_at", None), "timestamp", None)
        try:
            ts_value = float(ts()) if callable(ts) else None
        except Exception:  # noqa: BLE001 — defensive
            ts_value = None
        if forgotten_at and (ts_value is None or ts_value <= forgotten_at):
            continue
        # Only carry display_name for non-bot turns; assistant turns
        # always render as ``[assistant]`` in the assembled prompt.
        display_name = (
            None
            if role == "assistant"
            else getattr(getattr(msg, "author", None), "display_name", None)
        )
        text = ai_pictures.words_with_mark(msg, body) if role == "user" else body
        found.append(
            ai_conversation_service.ConversationTurn(
                user_id=author_id,
                message_ids=(mid,) if isinstance(mid, int) else (),
                role=role,
                text=text.strip(),
                ts=time.time() if ts_value is None else ts_value,
                display_name=display_name,
            )
        )
    ai_conversation_service.merge(guild_id, channel_id, found)
    return len(found)


async def _read_forgotten(guild_id: int) -> dict[str, float]:
    """When each channel's memory was cleared, by channel id."""
    raw = await get_setting(guild_id, AI_MEMORY_FORGOTTEN, default="")
    try:
        return {str(k): float(v) for k, v in json.loads(raw or "{}").items()}
    except (AttributeError, TypeError, ValueError):
        return {}


async def forget_channel(guild_id: int, channel_id: int, *, at: datetime) -> bool:
    """Forget this channel's chat, also for the history scan and after a restart.

    ``at`` is Discord's time of the command, so both sides use one clock.
    Returns whether anything was remembered.
    """
    async with _FORGET_LOCK:
        dropped = bool(ai_conversation_service.forget_channel(guild_id, channel_id))
        forgotten = await _read_forgotten(guild_id)
        forgotten[str(channel_id)] = max(
            at.timestamp(), forgotten.get(str(channel_id), 0.0)
        )
        newest = sorted(forgotten.items(), key=lambda item: item[1])[-_MAX_FORGOTTEN:]
        await set_setting(guild_id, AI_MEMORY_FORGOTTEN, json.dumps(dict(newest)))
    return dropped


__all__ = [
    "PROMPT_FLOOR_TURNS",
    "can_read_history",
    "forget_channel",
    "gather_recent_turns",
    "read_memory_settings",
]

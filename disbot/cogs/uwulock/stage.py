"""Uwulock MessageStage — route a locked member's messages to the relay.

Order 45 (passive tier boundary): after the auto-mod tier (a banned word is
removed before it could be reposted), after XP (30) so the member still
earns XP for what they wrote, and after the RPS input capture (40). It
short-circuits once it has deleted the original, so later stages (the 🍃
egg, the AI reply) never act on a message that is gone.

Skipped — the message stays as written:

* a server that has uwulock switched off, even while a lock is still being
  ended there (the setting is only read for a message from a locked member);
* members who are not locked and a server with no whole-server lock (two
  dict lookups — the hot path);
* under a whole-server lock only: staff (Manage Messages in the channel) and
  anyone the bot cannot classify, and messages past the channel's burst
  budget (:class:`RelayBudget` — a busy channel degrades to "as written"
  instead of hitting webhook rate limits). A member's own lock always wins
  over the server lock;
* counting and word-chain channels (``ctx.metadata["game_channel"]``), where
  the exact text is the move;
* real bot commands (``!balance``) — a command must run, not be reposted;
* anything :func:`cogs.uwulock.relay.relay_text` declines (attachments,
  unchanged text).
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from core.runtime.message_pipeline import (
    MessagePipelineContext,
    StageResult,
    is_bot_command,
)
from services import uwulock_service
from services.uwulock_config import is_enabled, load_strength

from .relay import relay_message

if TYPE_CHECKING:
    from cogs.uwulock_cog import UwulockCog

UWULOCK_STAGE_NAME = "uwulock"
# Between RPS (40) and the 🍃 egg (50). See the canonical stage-order table
# in core/runtime/message_pipeline.py.
UWULOCK_STAGE_ORDER = 45

# Whole-server lock: at most this many relays per channel per window. Each
# relay is a webhook send plus a delete; past the budget a message simply
# stays as written.
SERVER_BURST_LIMIT = 5
SERVER_BURST_SECONDS = 5.0
_MAX_TRACKED_CHANNELS = 512


class RelayBudget:
    """Per-channel sliding-window cap on whole-server-lock relays."""

    def __init__(
        self,
        limit: int = SERVER_BURST_LIMIT,
        window: float = SERVER_BURST_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.limit = limit
        self.window = window
        self._clock = clock
        self._sent: dict[int, deque[float]] = {}

    def allow(self, channel_id: int) -> bool:
        """Spend one relay in ``channel_id`` if the window has room."""
        now = self._clock()
        sent = self._sent.setdefault(channel_id, deque())
        while sent and now - sent[0] >= self.window:
            sent.popleft()
        if len(sent) >= self.limit:
            return False
        sent.append(now)
        if len(self._sent) > _MAX_TRACKED_CHANNELS:
            self._forget_idle(now)
        return True

    def release(self, channel_id: int) -> None:
        """Give back a relay that did not happen (the relay declined)."""
        sent = self._sent.get(channel_id)
        if sent:
            sent.pop()

    def _forget_idle(self, now: float) -> None:
        for channel_id in [
            cid
            for cid, sent in self._sent.items()
            if not sent or now - sent[-1] >= self.window
        ]:
            del self._sent[channel_id]


def server_lock_exempt(message: object) -> bool:
    """True when a whole-server lock leaves this author's message alone.

    Staff (Manage Messages in the channel) keep talking normally, and so does
    anyone whose permissions can't be read — never rewrite on a guess.
    """
    author = getattr(message, "author", None)
    if author is None or getattr(author, "bot", False):
        return True
    channel = getattr(message, "channel", None)
    try:
        perms = channel.permissions_for(author)  # type: ignore[union-attr]
    except Exception:  # noqa: BLE001 — unreadable → exempt
        return True
    return bool(getattr(perms, "manage_messages", True))


class UwulockStage:
    """Rewrite locked members' messages; short-circuit once relayed."""

    name = UWULOCK_STAGE_NAME
    order = UWULOCK_STAGE_ORDER

    def __init__(self, cog: UwulockCog) -> None:
        self.cog = cog
        self.budget = RelayBudget()

    async def process(self, ctx: MessagePipelineContext) -> StageResult:
        message = ctx.message
        guild = message.guild
        if guild is None:
            return StageResult()
        lock = uwulock_service.get_active(guild.id, message.author.id)
        if lock is None:
            lock = uwulock_service.get_server_lock(guild.id)
            if lock is None:
                return StageResult()
        if lock.unlock_at <= datetime.now(tz=timezone.utc):
            return StageResult()  # the expiry timer is about to end it
        if not await is_enabled(guild.id):
            return StageResult()
        if ctx.metadata.get("game_channel"):
            return StageResult()
        if is_bot_command(ctx.bot, message.content):
            return StageResult()
        if lock.is_server and server_lock_exempt(message):
            return StageResult()
        bot_user = ctx.bot.user
        if bot_user is None:
            return StageResult()
        if lock.is_server and not self.budget.allow(message.channel.id):
            return StageResult()

        relayed = await relay_message(
            message,
            self.cog.webhooks,
            bot_user.id,
            style=lock.style,
            strength=await load_strength(guild.id),
        )
        if relayed is None:
            if lock.is_server:
                # Nothing was sent (unchanged text, attachments, no
                # permission): the budget counts real relays only.
                self.budget.release(message.channel.id)
            return StageResult()
        text, score = relayed
        await uwulock_service.record_relay(
            guild.id,
            lock.user_id,
            message_id=message.id,
            channel_id=message.channel.id,
            line=text,
            score=score,
        )
        return StageResult(deleted=True, short_circuit=True)


__all__ = [
    "SERVER_BURST_LIMIT",
    "SERVER_BURST_SECONDS",
    "UWULOCK_STAGE_NAME",
    "UWULOCK_STAGE_ORDER",
    "RelayBudget",
    "UwulockStage",
    "is_bot_command",
    "server_lock_exempt",
]

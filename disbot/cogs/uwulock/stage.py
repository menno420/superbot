"""Uwulock MessageStage — route a locked member's messages to the relay.

Order 45 (passive tier boundary): after the auto-mod tier (a banned word is
removed before it could be reposted), after XP (30) so the member still
earns XP for what they wrote, and after the RPS input capture (40). It
short-circuits once it has deleted the original, so later stages (the 🍃
egg, the AI reply) never act on a message that is gone.

Skipped — the message stays as written:

* members who are not locked (one dict lookup — the hot path);
* counting and word-chain channels (``ctx.metadata["game_channel"]``), where
  the exact text is the move;
* real bot commands (``!balance``) — a command must run, not be reposted;
* anything :func:`cogs.uwulock.relay.relay_text` declines (attachments,
  unchanged text).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from core.runtime.message_pipeline import (
    MessagePipelineContext,
    StageResult,
    is_bot_command,
)
from services import uwulock_service

from .relay import relay_message

if TYPE_CHECKING:
    from cogs.uwulock_cog import UwulockCog

UWULOCK_STAGE_NAME = "uwulock"
# Between RPS (40) and the 🍃 egg (50). See the canonical stage-order table
# in core/runtime/message_pipeline.py.
UWULOCK_STAGE_ORDER = 45


class UwulockStage:
    """Rewrite locked members' messages; short-circuit once relayed."""

    name = UWULOCK_STAGE_NAME
    order = UWULOCK_STAGE_ORDER

    def __init__(self, cog: UwulockCog) -> None:
        self.cog = cog

    async def process(self, ctx: MessagePipelineContext) -> StageResult:
        message = ctx.message
        guild = message.guild
        if guild is None:
            return StageResult()
        lock = uwulock_service.get_active(guild.id, message.author.id)
        if lock is None:
            return StageResult()
        if lock.unlock_at <= datetime.now(tz=timezone.utc):
            return StageResult()  # the expiry timer is about to end it
        if ctx.metadata.get("game_channel"):
            return StageResult()
        if is_bot_command(ctx.bot, message.content):
            return StageResult()
        bot_user = ctx.bot.user
        if bot_user is None:
            return StageResult()

        relayed = await relay_message(
            message, self.cog.webhooks, bot_user.id, style=lock.style
        )
        if relayed is None:
            return StageResult()
        text, score = relayed
        await uwulock_service.record_relay(
            guild.id,
            message.author.id,
            message_id=message.id,
            channel_id=message.channel.id,
            line=text,
            score=score,
        )
        return StageResult(deleted=True, short_circuit=True)


__all__ = [
    "UWULOCK_STAGE_NAME",
    "UWULOCK_STAGE_ORDER",
    "UwulockStage",
    "is_bot_command",
]

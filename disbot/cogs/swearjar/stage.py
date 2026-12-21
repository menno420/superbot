"""Swear jar MessageStage — count the jar's words in each message.

Order 35 (rewards tier): after the auto-mod tier, so a message the
prohibited-words filter or automod deleted is never counted, and after XP
(30); before the RPS capture (40) and the uwulock relay (45), so a locked
member's swearing is counted from what they actually wrote. It never
short-circuits and never changes the message.

Skipped:

* servers where the jar is off (one cached setting read — the hot path);
* counting and word-chain channels (``ctx.metadata["game_channel"]``),
  where the exact text is the move;
* real bot commands (``!balance``).
"""

from __future__ import annotations

import logging

import discord

from core.runtime.message_pipeline import (
    MessagePipelineContext,
    StageResult,
    is_bot_command,
)
from services import swearjar_service
from services.swearjar_config import JAR_EMOJI, load_enabled, load_policy

logger = logging.getLogger("bot.swearjar")

SWEARJAR_STAGE_NAME = "swearjar"
# Between XP (30) and RPS (40). See the canonical stage-order table in
# core/runtime/message_pipeline.py.
SWEARJAR_STAGE_ORDER = 35


class SwearJarStage:
    """Count swearing into the server's jar; never short-circuits."""

    name = SWEARJAR_STAGE_NAME
    order = SWEARJAR_STAGE_ORDER

    async def process(self, ctx: MessagePipelineContext) -> StageResult:
        message = ctx.message
        guild = message.guild
        if guild is None or not message.content:
            return StageResult()
        if not await load_enabled(guild.id):
            return StageResult()
        if ctx.metadata.get("game_channel"):
            return StageResult()
        if is_bot_command(ctx.bot, message.content):
            return StageResult()

        policy = await load_policy(guild.id)
        hits = swearjar_service.count_swears(message.content, policy.words)
        if hits <= 0:
            return StageResult()
        await swearjar_service.record(guild.id, message.author.id, hits, policy)
        if policy.react:
            try:
                await message.add_reaction(JAR_EMOJI)
            except discord.DiscordException:
                pass  # no Add Reactions here, or the message is gone — counted anyway
        return StageResult()


__all__ = ["SWEARJAR_STAGE_NAME", "SWEARJAR_STAGE_ORDER", "SwearJarStage"]

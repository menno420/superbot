"""Uwulock relay: a message in the lock's speech style, reposted under the member's name.

The reposting itself is :mod:`services.message_repost`. What is left alone here (the
relay returns ``None`` and the message stays): whatever that service leaves alone, and
messages the rewrite would not change (``"123"``, links, code).
"""

from __future__ import annotations

import discord

from services import message_repost
from utils.speech_engine import DEFAULT_STRENGTH
from utils.speech_styles import rewrite_scored


def relay_text(
    message: discord.Message,
    style: str = "uwu",
    strength: str = DEFAULT_STRENGTH,
) -> tuple[str, int] | None:
    """The rewrite of ``message`` in ``style`` and its change score, or ``None``."""
    if not message_repost.only_text(message):
        return None
    text, score = rewrite_scored(style, message.content, strength)
    if score == 0 or text == message.content:
        return None
    return text, score


async def relay_message(
    message: discord.Message,
    cache: message_repost.WebhookCache,
    bot_user_id: int,
    style: str = "uwu",
    strength: str = DEFAULT_STRENGTH,
) -> tuple[str, int] | None:
    """Repost ``message`` in ``style`` and delete the original.

    Returns ``(rewritten_text, change_score)`` when the message was relayed,
    ``None`` when it was left untouched.
    """
    rewrite = relay_text(message, style, strength)
    if rewrite is None:
        return None
    done = await message_repost.repost(message, rewrite[0], cache, bot_user_id)
    return rewrite if done else None


__all__ = ["relay_message", "relay_text"]

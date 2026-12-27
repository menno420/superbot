"""Tells a member, in the channel, why an automatic filter removed their message.

Short, and gone after a few seconds. A burst gets one line, not one per message.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import discord

logger = logging.getLogger("bot.services.filter_notice")

SHOWN_SECONDS = 10

#: The rule in the moderation history → what the member reads after "removed: ".
WHY = {
    "automod.invite_link": "links to other Discord servers are not allowed here.",
    "automod.spam": "you sent too many messages in a short time.",
    "automod.duplicate": "you sent the same message too many times.",
    "automod.cross_channel_spam": "you wrote in too many channels at once.",
    "automod.mass_mentions": "it mentions too many people.",
    "automod.caps": "it is mostly in CAPITALS.",
    "cleanup.prohibited_words": "it has a word that is blocked here.",
    "image_moderation": "the picture is not allowed here.",
}

# (channel, member, rule) → when the last line was sent.
_told: dict[tuple[int, int, str], float] = {}


async def tell(message: Any, rule: str) -> bool:
    """Say why *message* was removed; whether a line was sent. Never raises."""
    why = WHY.get(rule) or WHY.get(rule.partition(".")[0])
    if why is None:
        return False
    now = time.monotonic()
    for key in [k for k, at in _told.items() if now - at >= SHOWN_SECONDS]:
        del _told[key]
    about = (message.channel.id, message.author.id, rule)
    if about in _told:
        return False
    _told[about] = now
    try:
        await message.channel.send(
            f"{message.author.mention}, your message was removed: {why}",
            delete_after=SHOWN_SECONDS,
            allowed_mentions=discord.AllowedMentions(
                everyone=False, roles=False, users=[message.author]
            ),
        )
    except discord.DiscordException as exc:
        logger.info("filter notice not sent in %s: %s", message.channel.id, exc)
        return False
    return True


__all__ = ["SHOWN_SECONDS", "WHY", "tell"]

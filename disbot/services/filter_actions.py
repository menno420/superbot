"""What an automatic filter does with a message it caught.

The one place for all of them, blocked words and pictures too. A server chooses per
filter: remove and warn, remove only, or only tell staff. The removal, the warning and
the note for staff go through :mod:`services.moderation_service`, so history, log and
timeouts stay in one place.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import discord

from services import moderation_service

logger = logging.getLogger("bot.services.filter_actions")

WARN, REMOVE, STAFF = "warn", "remove", "staff"
ACTIONS = (WARN, REMOVE, STAFF)

SHOWN_SECONDS = 10
#: Staff get one note per member, channel and filter in this time, not one per message.
STAFF_AGAIN_SECONDS = 60

#: The rule in the moderation history → what the member reads after "removed: ".
WHY = {
    "automod.invite_link": "Discord invite links are not allowed here.",
    "automod.spam": "you sent too many messages in a short time.",
    "automod.duplicate": "you sent the same message too many times.",
    "automod.cross_channel_spam": "you wrote in too many channels at once.",
    "automod.mass_mentions": "it mentions too many people.",
    "automod.caps": "it is mostly in CAPITALS.",
    "cleanup.prohibited_words": "it has a word that is blocked here.",
    "image_moderation": "the picture is not allowed here.",
}


class _Once:
    """Lets the same thing through once per *seconds*."""

    def __init__(self, seconds: float) -> None:
        self.seconds = seconds
        self.at: dict[tuple[int, int, str], float] = {}

    def __call__(self, message: Any, rule: str) -> bool:
        now = time.monotonic()
        for key in [k for k, at in self.at.items() if now - at >= self.seconds]:
            del self.at[key]
        about = (message.channel.id, message.author.id, rule)
        if about in self.at:
            return False
        self.at[about] = now
        return True


_told_member = _Once(SHOWN_SECONDS)
_told_staff = _Once(STAFF_AGAIN_SECONDS)


def reset_for_tests() -> None:
    _told_member.at.clear()
    _told_staff.at.clear()


async def act(
    message: Any, *, rule: str, reason: str, action: str, prefix: str = "Automod"
) -> bool:
    """Do what the server chose for this filter; whether the message is gone.

    ``prefix`` stands in front of the reason of a warning. Never raises. A message that
    the bot may not remove gets no warning: warnings add up to a timeout, for something
    that everybody can still read.
    """
    if action == STAFF:
        if _told_staff(message, rule):
            await moderation_service.flag(message, reason=reason, rule=rule)
        return False
    removed = await moderation_service.auto_delete(message, reason=reason, rule=rule)
    if not removed:
        return False
    await _tell_member(message, rule)
    if action == WARN and isinstance(message.author, discord.Member):
        try:
            await moderation_service.warn(
                message.author, reason=f"{prefix}: {reason}", actor_id=None
            )
        except discord.Forbidden:
            # Missing permission or a higher role: the outcome says so, and the
            # message was dealt with already.
            pass
        except Exception:  # noqa: BLE001 — a failed warning must not stop the bot
            logger.exception("filter warning failed for member %s", message.author.id)
    return True


async def _tell_member(message: Any, rule: str) -> None:
    """Say in the channel why a message went. Short, and gone after a few seconds."""
    why = WHY.get(rule) or WHY.get(rule.partition(".")[0])
    if why is None or not _told_member(message, rule):
        return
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


__all__ = ["ACTIONS", "REMOVE", "SHOWN_SECONDS", "STAFF", "WARN", "WHY", "act"]

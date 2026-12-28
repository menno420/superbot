"""What an automatic filter does with a message it caught.

The one place for all of them, blocked words and pictures too. A server chooses per
filter: remove and warn, remove only, or only tell staff. The removal, the warning and
the note for staff go through :mod:`services.moderation_service`, so history, log and
timeouts stay in one place.
"""

from __future__ import annotations

import asyncio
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
    "cleanup.word_list": "it has a word that is blocked here.",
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


#: Messages a filter removed or is removing → whether that worked. A new message and an
#: edit of it are two events that can overlap, and one message is punished once.
_removals: dict[int, asyncio.Future[bool]] = {}
_REMEMBERED = 500


async def _remove(message: Any, *, reason: str, rule: str) -> bool | None:
    """Remove *message*; ``None`` when another event of it already did."""
    # Look again after a failure: of several that waited, one tries and the rest wait.
    while (under_way := _removals.get(message.id)) is not None:
        if await asyncio.shield(under_way):
            return None
    mine = _removals[message.id] = asyncio.get_running_loop().create_future()
    done = [known for known, removal in _removals.items() if removal.done()]
    for known in done[:-_REMEMBERED]:
        del _removals[known]
    removed = False
    try:
        removed = await moderation_service.auto_delete(
            message, reason=reason, rule=rule
        )
    finally:
        mine.set_result(removed)
        if not removed and _removals.get(message.id) is mine:
            del _removals[message.id]
    return removed


def reset_for_tests() -> None:
    _removals.clear()
    _told_member.at.clear()
    _told_staff.at.clear()


async def act(
    message: Any,
    *,
    rule: str,
    reason: str,
    action: str,
    prefix: str = "Automod",
    text: str = "",
    which: str = "",
) -> bool:
    """Do what the server chose for this filter; whether the message is gone.

    ``prefix`` stands in front of the reason of a warning. ``text`` is the server's own
    line for the member and ``which`` tells filters apart that share a rule. Never raises. A message that
    the bot may not remove gets no warning: warnings add up to a timeout, for something
    that everybody can still read. When a message and its edit are caught together, the
    first one decides what happens.
    """
    if action == STAFF:
        if _told_staff(message, which or rule):
            await moderation_service.flag(message, reason=reason, rule=rule)
        return False
    removed = await _remove(message, reason=reason, rule=rule)
    if not removed:
        return removed is None  # gone, and dealt with by the other event
    await _tell_member(message, rule, text)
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


def our_text(rule: str) -> str:
    """What the member reads when the server has no words of its own, or ""."""
    why = WHY.get(rule) or WHY.get(rule.partition(".")[0])
    return f"your message was removed: {why}" if why else ""


async def _text_for(guild_id: int, rule: str, own: str = "") -> str:
    """The line for the member in this server; "" when it does not want one."""
    from services.message_filters import FILTERS
    from services.settings_resolution import resolve_value

    ours = our_text(rule)
    try:
        if await resolve_value(guild_id, "automod", "tell_member", True) is not True:
            return ""
        if rule == "cleanup.word_list":
            pass  # a list brings its own line
        elif rule == "cleanup.prohibited_words":
            own = await resolve_value(guild_id, "cleanup", "words_text", "")
        elif rule.partition(".")[0] == "image_moderation":
            own = await resolve_value(guild_id, "image_moderation", "member_text", "")
        else:
            name = next(f.text for f in FILTERS if f.rule == rule)
            own = await resolve_value(guild_id, "automod", name, "")
        return " ".join(str(own or "").split()) or ours
    except Exception:  # noqa: BLE001 — unreadable: the member still hears why
        logger.warning("filters: text for members of guild %s unreadable", guild_id)
    return ours


async def _tell_member(message: Any, rule: str, own: str = "") -> None:
    """Say in the channel why a message went. Short, and gone after a few seconds."""
    if not our_text(rule) or not _told_member(message, rule):
        return
    text = await _text_for(message.guild.id, rule, own)
    if not text:
        return
    try:
        await message.channel.send(
            f"{message.author.mention}, {text}",
            delete_after=SHOWN_SECONDS,
            allowed_mentions=discord.AllowedMentions(
                everyone=False, roles=False, users=[message.author]
            ),
        )
    except discord.DiscordException as exc:
        logger.info("filter notice not sent in %s: %s", message.channel.id, exc)


__all__ = [
    "ACTIONS",
    "REMOVE",
    "SHOWN_SECONDS",
    "STAFF",
    "WARN",
    "WHY",
    "act",
    "our_text",
]

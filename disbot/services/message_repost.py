"""Repost a member's message in other words, under their own name and avatar.

A bot can not edit somebody else's message. It can send the new text through a channel
webhook that borrows the member's name and avatar (Discord shows an APP tag), and then
delete the original. Everything that changes what a member wrote goes through here.

First send, then delete, so a failed send never loses what somebody wrote. When the
original can't be deleted, or its author deleted it in the meantime, the repost is taken
back: never two copies, and never one the author removed.

A reply keeps its place: the repost starts with a small link to the message it answers.
Mentions in a repost never ping.

:func:`repost` returns ``False`` and leaves the message alone when:

* it has attachments, stickers or a poll, or is forwarded (:func:`only_text`);
* the new text does not fit in one message;
* the bot lacks Manage Webhooks or Manage Messages, or the channel has no webhooks.

The message log asks :func:`was_reposted`, so that a repost is not logged as a deletion.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections import OrderedDict

import discord

logger = logging.getLogger("bot.services.message_repost")

WEBHOOK_NAME = "SuperBot repost"
# Channels where uwulock was used have one under its older name.
_OUR_NAMES = frozenset({WEBHOOK_NAME, "SuperBot uwulock"})

# Discord's hard limit for a message body.
MAX_MESSAGE_LEN = 2000

# How many reposted originals to remember for the message log.
_MEMORY = 500
_reposted: OrderedDict[int, None] = OrderedDict()

# Discord rejects webhook usernames containing these words.
_FORBIDDEN_NAME_PARTS = re.compile(r"discord|clyde", re.IGNORECASE)


def safe_webhook_name(display_name: str) -> str:
    """A webhook username Discord will accept for ``display_name``."""
    name = _FORBIDDEN_NAME_PARTS.sub(lambda m: m.group(0)[:-1] + "·", display_name)
    name = name.strip()[:80]
    return name or "member"


def mark_reposted(message_id: int) -> None:
    """Remember an original that a repost replaces (bounded memory)."""
    _reposted[message_id] = None
    while len(_reposted) > _MEMORY:
        _reposted.popitem(last=False)


def forget_reposted(message_id: int) -> None:
    """The original was not replaced after all."""
    _reposted.pop(message_id, None)


def was_reposted(message_id: int) -> bool:
    """Whether the bot itself deleted this message, to repost it."""
    return message_id in _reposted


def reset_for_tests() -> None:
    _reposted.clear()


def only_text(message: discord.Message) -> bool:
    """Whether the words are all there is, so that a repost loses nothing."""
    return bool((message.content or "").strip()) and not (
        message.attachments
        or message.stickers
        or getattr(message, "poll", None)
        or getattr(message, "message_snapshots", None)
    )


def _reply_line(message: discord.Message) -> str:
    """``-# ↪ Ann`` with a link, for a reply; empty otherwise."""
    reference = getattr(message, "reference", None)
    if reference is None or reference.message_id is None:
        return ""
    answered = reference.resolved
    if isinstance(answered, discord.Message):
        name = re.sub(r"[\\\[\]()\n]", "", answered.author.display_name)[:40]
        name = discord.utils.escape_markdown(name) or "a message"
    else:
        name = "a message"
    return f"-# ↪ [{name}]({reference.jump_url})\n"


class WebhookCache:
    """One reusable webhook per channel, found or created on first use."""

    def __init__(self) -> None:
        self._hooks: dict[int, discord.Webhook] = {}
        self._locks: dict[int, asyncio.Lock] = {}

    def drop(self, channel_id: int) -> None:
        self._hooks.pop(channel_id, None)

    async def get(
        self,
        channel: discord.abc.GuildChannel,
        bot_user_id: int,
    ) -> discord.Webhook | None:
        cached = self._hooks.get(channel.id)
        if cached is not None:
            return cached
        lock = self._locks.setdefault(channel.id, asyncio.Lock())
        async with lock:
            cached = self._hooks.get(channel.id)
            if cached is not None:
                return cached
            try:
                hooks = await channel.webhooks()  # type: ignore[attr-defined]
                hook = next(
                    (
                        h
                        for h in hooks
                        if h.name in _OUR_NAMES
                        and h.token
                        and h.user is not None
                        and h.user.id == bot_user_id
                    ),
                    None,
                )
                if hook is None:
                    hook = await channel.create_webhook(  # type: ignore[attr-defined]
                        name=WEBHOOK_NAME,
                        reason="Reposts members' messages in another way",
                    )
            except (discord.Forbidden, discord.HTTPException, AttributeError):
                logger.info("repost: no webhook available in channel %s", channel.id)
                return None
            self._hooks[channel.id] = hook
            return hook


def _webhook_home(
    channel: discord.abc.Messageable,
) -> tuple[discord.abc.GuildChannel | None, discord.Thread | None]:
    """The channel that owns the webhook, and the thread to post into (if any)."""
    if isinstance(channel, discord.Thread):
        return channel.parent, channel
    if isinstance(channel, discord.abc.GuildChannel):
        return channel, None
    return None, None


async def repost(
    message: discord.Message,
    text: str,
    cache: WebhookCache,
    bot_user_id: int,
) -> bool:
    """Replace *message* by *text* under the same name; whether that happened."""
    if not only_text(message):
        return False
    parent, thread = _webhook_home(message.channel)
    if parent is None or message.guild is None or not hasattr(parent, "create_webhook"):
        return False
    perms = message.channel.permissions_for(message.guild.me)  # type: ignore[union-attr]
    if not (perms.manage_webhooks and perms.manage_messages):
        return False
    posted = _reply_line(message) + text
    if len(posted) > MAX_MESSAGE_LEN:
        return False
    author = message.author
    kwargs: dict = {
        "content": posted,
        "username": safe_webhook_name(author.display_name),
        "avatar_url": author.display_avatar.url,
        "allowed_mentions": discord.AllowedMentions.none(),
        "wait": True,  # the repost, so it can be taken back
    }
    if thread is not None:
        kwargs["thread"] = thread

    for attempt in (1, 2):
        hook = await cache.get(parent, bot_user_id)
        if hook is None:
            return False
        try:
            sent = await hook.send(**kwargs)
            break
        except discord.NotFound:
            # Someone deleted the webhook: make a fresh one once.
            cache.drop(parent.id)
            if attempt == 2:
                return False
        except discord.HTTPException:
            logger.info("repost: send failed in channel %s", parent.id)
            return False

    mark_reposted(message.id)
    try:
        await message.delete()
    except discord.HTTPException:
        # Still there, or already deleted by its author. Either way the repost
        # has no business here.
        forget_reposted(message.id)
        logger.info("repost: original %s was not ours to replace", message.id)
        try:
            await sent.delete()
        except discord.HTTPException:
            logger.warning("repost: could not take back %s", sent.id)
        return False
    return True


#: Shared by everything that reposts: one webhook per channel, however many use it.
WEBHOOKS = WebhookCache()


__all__ = [
    "MAX_MESSAGE_LEN",
    "WEBHOOKS",
    "WEBHOOK_NAME",
    "WebhookCache",
    "forget_reposted",
    "mark_reposted",
    "only_text",
    "repost",
    "safe_webhook_name",
    "was_reposted",
]

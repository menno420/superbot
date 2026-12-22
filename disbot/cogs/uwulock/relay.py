"""Uwulock relay — repost one message in the lock's speech style under the member's name.

Bots cannot edit another member's message, so the relay **reposts** the
rewrite through a channel webhook that borrows the member's display name
and avatar (Discord shows such messages with an APP tag), then deletes the
original. The order is deliberate: send first, delete second, so a failed
send never loses what the member wrote. When the original can't be deleted, or
its author deleted it in the meantime, the repost is taken back: never two
copies, and never one the author removed.

A reply keeps its place: the repost starts with a small link to the message it
answers.

What is left alone (the relay returns ``None`` and the message stays):

* messages with attachments, stickers or a poll — only plain text is
  rewritten;
* forwarded messages (someone else's words);
* messages the rewrite would not change (``"123"``, links, code), and ones that
  would no longer fit in one message;
* channels where the bot lacks Manage Webhooks or Manage Messages, or that
  cannot host a webhook.

Mentions in the repost never ping (``AllowedMentions.none()``).
"""

from __future__ import annotations

import asyncio
import logging
import re

import discord

from services import uwulock_service
from utils.speech_engine import DEFAULT_STRENGTH, MAX_MESSAGE_LEN
from utils.speech_styles import rewrite_scored

logger = logging.getLogger("bot.cogs.uwulock")

WEBHOOK_NAME = "SuperBot uwulock"

# Discord rejects webhook usernames containing these words.
_FORBIDDEN_NAME_PARTS = re.compile(r"discord|clyde", re.IGNORECASE)


def safe_webhook_name(display_name: str) -> str:
    """A webhook username Discord will accept for ``display_name``."""
    name = _FORBIDDEN_NAME_PARTS.sub(lambda m: m.group(0)[:-1] + "·", display_name)
    name = name.strip()[:80]
    return name or "uwulocked member"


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


def relay_text(
    message: discord.Message,
    style: str = "uwu",
    strength: str = DEFAULT_STRENGTH,
) -> tuple[str, int] | None:
    """The rewrite of ``message`` in ``style`` and its change score, or ``None``."""
    content = message.content or ""
    if not content.strip():
        return None
    if message.attachments or message.stickers or getattr(message, "poll", None):
        return None
    if getattr(message, "message_snapshots", None):
        return None
    text, score = rewrite_scored(style, content, strength)
    if score == 0 or text == content:
        return None
    return text, score


class WebhookCache:
    """One reusable relay webhook per channel, created on first use."""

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
                        if h.name == WEBHOOK_NAME
                        and h.token
                        and h.user is not None
                        and h.user.id == bot_user_id
                    ),
                    None,
                )
                if hook is None:
                    hook = await channel.create_webhook(  # type: ignore[attr-defined]
                        name=WEBHOOK_NAME,
                        reason="uwulock: reposts locked members' messages",
                    )
            except (discord.Forbidden, discord.HTTPException, AttributeError):
                logger.info(
                    "uwulock: no relay webhook available in channel %s", channel.id
                )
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


async def relay_message(
    message: discord.Message,
    cache: WebhookCache,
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
    parent, thread = _webhook_home(message.channel)
    if parent is None or message.guild is None or not hasattr(parent, "create_webhook"):
        return None
    perms = message.channel.permissions_for(message.guild.me)  # type: ignore[union-attr]
    if not (perms.manage_webhooks and perms.manage_messages):
        return None

    text, score = rewrite
    posted = _reply_line(message) + text
    if len(posted) > MAX_MESSAGE_LEN:
        return None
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
            return None
        try:
            repost = await hook.send(**kwargs)
            break
        except discord.NotFound:
            # Someone deleted the relay webhook — make a fresh one once.
            cache.drop(parent.id)
            if attempt == 2:
                return None
        except discord.HTTPException:
            logger.info("uwulock: relay send failed in channel %s", parent.id)
            return None

    uwulock_service.mark_relayed(message.id)
    try:
        await message.delete()
    except discord.HTTPException:
        # Still there, or already deleted by its author. Either way the repost
        # has no business here.
        uwulock_service.forget_relayed(message.id)
        logger.info("uwulock: original %s was not ours to replace", message.id)
        try:
            await repost.delete()
        except discord.HTTPException:
            logger.warning("uwulock: could not take back repost %s", repost.id)
        return None
    return text, score


__all__ = [
    "WEBHOOK_NAME",
    "WebhookCache",
    "relay_message",
    "relay_text",
    "safe_webhook_name",
]

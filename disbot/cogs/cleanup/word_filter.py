"""Prohibited-word filter helpers for the cleanup cog.

Split out of ``cogs/cleanup_cog.py`` to keep the cog under the S4.6 size
threshold. Matching itself lives in :mod:`utils.text_obfuscation`; this module
holds the decision (exact + optional anti-evasion pass), the audited delete,
and the edit-event predicate.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from typing import Any

import discord

from core.runtime.permission_checks import member_has_perms_or_owner
from services import moderation_service
from utils.text_obfuscation import find_obfuscated_match


async def text_to_check(bot: Any, message: Any) -> str | None:
    """The part of *message* the word filter judges; ``None`` when it is exempt.

    Everything, unless the message really runs a command of this bot: then the
    text after the command's name. Only two commands may carry a banned word:
    ``word add/remove`` by an administrator and ``cleanuphistory`` by someone
    who may manage messages.
    """
    content = message.content
    found = await bot.get_prefix(message)
    for prefix in [found] if isinstance(found, str) else found:
        if not content.startswith(prefix):
            continue
        rest = content[len(prefix) :]
        if not rest or rest[0].isspace():
            continue
        name, *after = rest.split(maxsplit=1)
        command = bot.get_command(name)
        if command is None:
            continue
        text = after[0] if after else ""
        words = text.split(maxsplit=1)
        if command.name == "word" and words and words[0].lower() in {"add", "remove"}:
            exempt = member_has_perms_or_owner(message.author, administrator=True)
        elif command.name == "cleanuphistory":
            exempt = member_has_perms_or_owner(message.author, manage_messages=True)
        else:
            exempt = False
        return None if exempt else text
    return content


def is_prohibited(
    content: str,
    patterns: Sequence[re.Pattern[str]],
    *,
    strict: bool,
    words: Sequence[str],
) -> bool:
    """Whether *content* trips the guild's word filter.

    Exact pass (always on): each compiled ``compile_word_pattern`` on the raw
    content. Anti-evasion pass (opt-in, migration 097): de-obfuscate and
    re-match, catching leet / confusable / invisible-character / spaced-letter
    / stretched-letter bypasses.
    """
    if any(pattern.search(content) for pattern in patterns):
        return True
    return strict and find_obfuscated_match(content, words) is not None


def edit_changed_content(payload: discord.RawMessageUpdateEvent) -> bool:
    """Whether a raw edit event needs a filter re-check.

    Skips DMs, bot authors, and edits that did not change the text (embed
    unfurls, pins). An uncached original is treated as changed.
    """
    after = payload.message
    if payload.guild_id is None or after.author.bot:
        return False
    before = payload.cached_message
    return before is None or before.content != after.content


async def delete_prohibited(message, logger: logging.Logger) -> bool:
    """Remove a prohibited-word match (audited), post a brief notice; whether it went.

    Routes through ``moderation_service.auto_delete`` (``mod_logs`` +
    ``EVT_MOD_ACTION``) for both passes and for edits.
    """
    deleted = await moderation_service.auto_delete(
        message,
        reason="Prohibited word match",
        rule="cleanup.prohibited_words",
    )
    if not deleted:
        # Still there (missing permission): say nothing untrue, and let the later
        # checks, such as automod, look at the message too.
        return False
    try:
        warning_msg = await message.channel.send(
            f"A message from {message.author.mention} was deleted "
            "because it contained prohibited content.",
        )
        await warning_msg.delete(delay=10)
    except discord.DiscordException as e:
        logger.error("Failed to post prohibited-word warning: %s", e)
    return True

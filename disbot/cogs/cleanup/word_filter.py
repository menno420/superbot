"""Prohibited-word filter helpers for the cleanup cog.

Split out of ``cogs/cleanup_cog.py`` to keep the cog under the S4.6 size
threshold. Matching itself lives in :mod:`utils.text_obfuscation`; this module
holds the decision (exact + optional anti-evasion pass), the audited delete,
and the edit-event predicate.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from core.runtime.permission_checks import member_has_perms_or_owner
from services import filter_actions, message_filters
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


async def act(message: Any) -> bool:
    """Do what the server chose for a blocked word; whether the message went.

    Still there, because the bot may not remove it or staff are only told: the later
    checks, such as spam, look at the message too.
    """
    from services.settings_resolution import resolve_value

    try:
        action = await resolve_value(
            message.guild.id, "cleanup", "words_action", filter_actions.REMOVE
        )
    except Exception:  # noqa: BLE001 — an unreadable choice: as it always was
        action = filter_actions.REMOVE
    action = await message_filters.words_action_in(
        message.guild.id, message.channel, action
    )
    return await filter_actions.act(
        message,
        rule="cleanup.prohibited_words",
        reason="Prohibited word match",
        action=action,
        prefix="Blocked words",
    )

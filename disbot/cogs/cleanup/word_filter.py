"""Prohibited-word filter helpers for the cleanup cog.

Split out of ``cogs/cleanup_cog.py`` to keep the cog under the S4.6 size
threshold. Matching itself lives in :mod:`utils.text_obfuscation`; this module
holds the decision (exact + optional anti-evasion pass), the audited delete,
and the edit-event predicate.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from core.runtime.permission_checks import member_has_perms_or_owner
from services import filter_actions, message_filters, word_lists
from utils.message_text import with_forwarded
from utils.text_obfuscation import matcher_for


async def text_to_check(bot: Any, message: Any) -> str:
    """The words of *message* the word filter judges; "" when there are none.

    What the member typed, as far as :func:`_typed_to_check` does not exempt it, and what
    was forwarded. A command in a forward does not run, so it is text like any other.
    """
    return with_forwarded(message, await _typed_to_check(bot, message))


async def _typed_to_check(bot: Any, message: Any) -> str | None:
    """What the member typed; ``None`` when it is exempt.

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


def is_prohibited(content: str, words: Sequence[str], *, strict: bool) -> bool:
    """Whether *content* trips the guild's word filter.

    ``strict`` (opt-in, migration 097) also catches leet / confusable /
    invisible-character / spaced-letter / stretched-letter bypasses.
    """
    return matcher_for(words).find(content, strict=strict) is not None


async def check(bot: Any, message: Any, words: Sequence[str], strict: bool) -> bool:
    """Whether *message* went because of the blocked words or another word list.

    Every list that catches it counts. The strictest one acts, so a list that only tells
    staff never keeps a message in the channel that another list removes. Still there,
    because the bot may not remove it or staff are only told: the later checks, such as
    spam, look at the message too.
    """
    guild_id, channel = message.guild.id, message.channel
    lists = await word_lists.for_messages(guild_id)
    if not words and not lists:
        return False
    text = await text_to_check(bot, message)
    if not text:
        return False
    # Where a list works is asked only now: nearly every message ends here.
    caught: list[tuple[str, word_lists.WordList | None]] = []
    if (
        words
        and is_prohibited(text, words, strict=strict)
        and await message_filters.words_work_in(guild_id, channel)
    ):
        caught.append((await _words_action(message), None))
    for one in lists:
        if one.catches(text, strict=strict) and await message_filters.list_works_in(
            guild_id, channel, one
        ):
            name = message_filters.of_list(one).action
            action = await message_filters.words_action_in(
                guild_id, channel, one.action, name
            )
            caught.append((action, one))
    if not caught or await message_filters.skips_staff(guild_id, message.author):
        return False
    for action, which in sorted(
        caught, key=lambda found: filter_actions.ACTIONS.index(found[0])
    ):
        if await _act(message, action, which):
            return True
    return False


async def _words_action(message: Any) -> str:
    """What this server, or this channel, does with a blocked word."""
    from services.settings_resolution import resolve_value

    try:
        action = await resolve_value(
            message.guild.id, "cleanup", "words_action", filter_actions.REMOVE
        )
    except Exception:  # noqa: BLE001 — an unreadable choice: as it always was
        action = filter_actions.REMOVE
    return await message_filters.words_action_in(
        message.guild.id, message.channel, action
    )


async def _act(message: Any, action: str, one: word_lists.WordList | None) -> bool:
    if one is not None:
        return await filter_actions.act(
            message,
            rule="cleanup.word_list",
            reason=f"Word list “{one.name}”",
            action=action,
            prefix="Blocked words",
            text=one.member_text,
            which=one.key,
        )
    return await filter_actions.act(
        message,
        rule="cleanup.prohibited_words",
        reason="Prohibited word match",
        action=action,
        prefix="Blocked words",
    )

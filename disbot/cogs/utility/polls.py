"""The Utility hub's reaction polls."""

from __future__ import annotations

from collections.abc import Sequence

import discord

from core.runtime.refusals import permission_names
from utils.ui_constants import INFO_COLOR

#: One reaction for each answer of a poll. Ten has an emoji of its own.
POLL_MARKS = tuple(f"{n}\N{COMBINING ENCLOSING KEYCAP}" for n in range(1, 10)) + (
    "\N{KEYCAP TEN}",
)

# A poll nobody can vote on is worse than none, so all are checked before posting.
_NEEDED = ("send_messages", "embed_links", "add_reactions", "read_message_history")


def poll_blocker(channel: object) -> str | None:
    """Why a poll can't be posted in ``channel``, or ``None`` when it can."""
    guild = getattr(channel, "guild", None)
    if guild is None or not hasattr(channel, "permissions_for"):
        return None
    permissions = channel.permissions_for(guild.me)
    needed = list(_NEEDED)
    if isinstance(channel, discord.Thread):
        needed[0] = "send_messages_in_threads"
    missing = [name for name in needed if getattr(permissions, name, True) is False]
    if not missing:
        return None
    return (
        f"❌ I didn't post the poll: I'm missing {permission_names(missing)} "
        "here. A server admin can allow it, or you can run the poll in "
        "another channel."
    )


def poll_embed(question: str, options: Sequence[str]) -> discord.Embed:
    return discord.Embed(
        title=f"Poll: {question}"[:256],
        description="\n".join(f"{i}. {opt}" for i, opt in enumerate(options, 1))[:4096],
        color=INFO_COLOR,
    )


async def add_poll_marks(poll: discord.Message, count: int) -> None:
    for mark in POLL_MARKS[:count]:
        await poll.add_reaction(mark)

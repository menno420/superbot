"""The stories there are: the written ones, and those an AI wrote for one server.

The written ones are files (:mod:`services.adventure.story`). The others are rows
in ``adventure_stories``; a story never changes once it is kept, so every story that
was read stays in memory. Their key is ``ai`` with the number of the row.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from services.adventure import modes
from services.adventure.config import AI_STORIES_PER_SERVER, AI_STORY_TRIES_A_DAY
from services.adventure.story import Story, StoryError, parse, stories
from utils.db import adventure_stories as db
from utils.db import pool

if TYPE_CHECKING:
    import asyncpg

logger = logging.getLogger("bot.services.adventure.library")

_PREFIX = "ai"
_read: dict[str, Story] = {}


class LibraryError(ValueError):
    """A request that cannot be carried out; the message is user-facing."""


def is_invented(key: str) -> bool:
    return key.startswith(_PREFIX) and key[len(_PREFIX) :].isdigit()


def known(key: str) -> Story | None:
    """A story that is a file or was read before; see :func:`load`."""
    return stories().get(key) or _read.get(key)


async def load(key: str, *, conn: asyncpg.Connection | None = None) -> Story | None:
    """A story by its key, from the database when it has to be."""
    found = known(key)
    if found is None and is_invented(key):
        row = await db.get(int(key[len(_PREFIX) :]), conn=conn)
        found = _story(row) if row else None
    return found


def _story(row: dict[str, Any]) -> Story | None:
    key = f"{_PREFIX}{row['id']}"
    if key not in _read:
        try:
            _read[key] = parse(key, row["body"])
        except StoryError as exc:  # the check became stricter since
            logger.warning("adventure story %s can't be used any more: %s", key, exc)
            return None
    return _read[key]


async def of_server(guild_id: int) -> list[Story]:
    """The stories an AI wrote for this server, oldest first.

    One that is rougher than the server's mode now is left out, and comes back when
    the mode does.
    """
    return (await _split(guild_id))[0]


async def hidden(guild_id: int) -> list[Story]:
    """The ones that are left out now: only for admins, to remove them."""
    return (await _split(guild_id))[1]


async def _split(guild_id: int) -> tuple[list[Story], list[Story]]:
    rows = await db.of_guild(guild_id)
    told = [story for story in map(_story, rows) if story is not None]
    if not told:
        return [], []
    mode = await modes.story_mode(guild_id)
    return (
        [story for story in told if story.mode.rank <= mode.rank],
        [story for story in told if story.mode.rank > mode.rank],
    )


async def is_here(guild_id: int, key: str) -> bool:
    """Whether this server can play this story."""
    if key in stories():
        return True
    return any(story.key == key for story in await of_server(guild_id))


async def take_try(guild_id: int) -> None:
    """Count one try of today (raises :class:`LibraryError` at a limit)."""
    if await db.count(guild_id) >= AI_STORIES_PER_SERVER:
        raise LibraryError(
            f"This server has {AI_STORIES_PER_SERVER} stories by the AI already. "
            "Staff can remove one first; admins find hidden ones in /adventuremode.",
        )
    if not await db.count_try(guild_id, AI_STORY_TRIES_A_DAY):
        raise LibraryError(
            f"The AI writes at most {AI_STORY_TRIES_A_DAY} stories a day for a server. "
            "Try it again tomorrow.",
        )


async def keep(guild_id: int, raw: dict[str, Any]) -> Story:
    """Keep a story that passed every check."""
    row = {"id": await db.insert(guild_id, raw), "body": raw}
    story = _story(row)
    if story is None:
        raise LibraryError("This story could not be kept.")
    return story


async def remove(guild_id: int, key: str) -> None:
    """Take a story of this server away, with its pictures."""
    if not is_invented(key):
        raise LibraryError("Only a story by the AI can be removed.")
    async with pool.transaction() as conn:
        if not await db.delete(guild_id, int(key[len(_PREFIX) :]), key, conn=conn):
            raise LibraryError(
                "Somebody is playing this story, or it is gone already.",
            )
    _read.pop(key, None)


__all__ = [
    "LibraryError",
    "hidden",
    "is_here",
    "is_invented",
    "keep",
    "known",
    "load",
    "of_server",
    "remove",
    "take_try",
]

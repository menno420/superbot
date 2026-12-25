"""The last level-ups in each server, for Leaderboard and `!spotlight`.

Kept in memory: after a restart the list starts empty.
"""

from __future__ import annotations

import logging
from collections import deque

from services import member_menu, score_service

MAX_ENTRIES = 5

_feed: dict[int, deque[tuple[int, str]]] = {}


def add(guild_id: int, user_id: int, text: str) -> None:
    """Remember one level-up."""
    _feed.setdefault(guild_id, deque(maxlen=MAX_ENTRIES)).append((user_id, text))


async def recent(guild_id: int) -> list[str]:
    """The newest first, without members who hide themselves."""
    entries = list(_feed.get(guild_id, ()))
    if not entries:
        return []
    try:
        hidden = await score_service.hidden_members(guild_id, "xp")
        visible = {
            uid
            for uid in {user for user, _ in entries} - hidden
            if await member_menu.announces_levels(uid, guild_id)
        }
    except Exception:
        logging.getLogger(__name__).warning(
            "Level feed unavailable: visibility check failed"
        )
        return []
    return [text for user_id, text in reversed(entries) if user_id in visible]


def servers() -> list[int]:
    return list(_feed)


def forget(guild_id: int) -> None:
    _feed.pop(guild_id, None)

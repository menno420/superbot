"""The adventure modes that a channel has of its own; without one it follows the server.

This module owns those rows. What counts somewhere is asked with
:func:`services.adventure.modes.story_mode` and ``picture_level``.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any

import discord

from services.ai_gateway import PictureLevel, StoryMode
from services.audit_events import emit_audit_action
from utils.db import adventure_places as db
from utils.guild_config_accessors import TypedAccessor

STORY, PICTURE = "story_mode", "picture_level"
_KINDS: dict[str, type[StoryMode] | type[PictureLevel]] = {
    STORY: StoryMode,
    PICTURE: PictureLevel,
}

#: Channel → ``story_mode`` or ``picture_level`` → its own value.
Places = dict[int, dict[str, str]]


def place_id(channel: Any) -> int | None:
    """The channel whose choice counts here: a thread follows its channel."""
    if isinstance(channel, discord.Thread):
        return channel.parent_id
    return getattr(channel, "id", None)


def _load(guild_id: int) -> Callable[[], Awaitable[Places]]:
    async def load() -> Places:
        found: Places = {}
        for row in await db.of_guild(guild_id):
            found.setdefault(int(row["channel_id"]), {})[row["name"]] = row["value"]
        return found

    return load


_places: TypedAccessor[Places] = TypedAccessor("adventure_channel_modes", _load)


async def of_guild(guild_id: int) -> Places:
    """Every choice of a channel in this server (cached)."""
    return await _places.get(guild_id)


async def choose(
    guild_id: int, channel_id: int, name: str, value: str | None, actor_id: int
) -> None:
    """Save a channel's own choice; ``None`` is "the same as the server".

    The caller checked that the actor is an administrator. Raises ``ValueError`` for a
    value that does not exist, before anything is written.
    """
    if value is not None:
        value = _KINDS[name](value).value
    before = (await of_guild(guild_id)).get(channel_id, {}).get(name)
    if value == before:
        return
    try:
        if value is None:
            await db.clear_channel_mode(guild_id, channel_id, name)
        else:
            await db.set_channel_mode(guild_id, channel_id, name, value, actor_id)
    finally:
        _places.invalidate(guild_id)
    await emit_audit_action(
        mutation_id=str(uuid.uuid4()),
        subsystem="adventure",
        mutation_type="set_adventure_channel_mode",
        target=f"channel:{channel_id}",
        scope="channel",
        guild_id=guild_id,
        prev_value=f"{name}: {before or 'same as the server'}",
        new_value=f"{name}: {value or 'same as the server'}",
        actor_id=actor_id,
        actor_type="user",
        occurred_at=datetime.now(tz=timezone.utc),
    )


async def forget(guild_id: int, channel_id: int) -> None:
    """Drop the choices of a channel that was deleted in Discord."""
    if channel_id in await of_guild(guild_id):
        await db.delete_channel(guild_id, channel_id)
        _places.invalidate(guild_id)


__all__ = ["PICTURE", "STORY", "Places", "choose", "forget", "of_guild", "place_id"]

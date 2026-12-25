"""The pictures of rankings and quizzes: a server's style, and who is on them.

A server picks one style for all of them. ``auto`` gives every board and every
quiz topic its own background; a scene name uses that one everywhere; ``bars``
is the older picture with plain bars; ``none`` leaves pictures out.
"""

from __future__ import annotations

import asyncio
import logging
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import replace

import discord

from core.runtime import resources
from services.xp_helpers import fetch_avatar_png
from utils.scenes import DEFAULT, OWN, PLAIN, SCENES
from utils.score_pictures import PictureRow, render_ranking

logger = logging.getLogger("bot.services.pictures")

SUBSYSTEM = "leaderboard"
SETTING = "picture_style"
CAPABILITY = "leaderboard.settings.configure"
AUTO = "auto"
BARS = "bars"
NONE = "none"
STYLES: tuple[str, ...] = (AUTO, *SCENES, BARS, NONE)

AVATAR_SECONDS = 2.0  # a slow picture host must not hold up a board
_PODIUM = 3
_AVATARS_KEPT = 300
_avatars: OrderedDict[str, bytes] = OrderedDict()


async def load_style(guild_id: int) -> str:
    """The style this server chose; an unknown one counts as ``auto``."""
    from services.settings_resolution import resolve_value

    value = str(await resolve_value(guild_id, SUBSYSTEM, SETTING, AUTO))
    if value in STYLES:
        return value
    from services import server_background_service

    return value if await server_background_service.load(guild_id, value) else AUTO


def is_style(value: object) -> bool:
    """Whether ``value`` can be saved: a style of the bot or a server's own."""
    from services import server_background_service

    return value in STYLES or server_background_service.is_key(value)


async def may_choose(user: object, guild: discord.Guild | None) -> bool:
    """Whether this member may change the style of the server."""
    from governance.capability import actor_holds_capability

    return (await actor_holds_capability(user, guild, CAPABILITY)).allowed


def scene_for(style: str, own: str = DEFAULT) -> str | None:
    """The background to draw, or ``None`` for no picture.

    ``own`` is what the board or the topic has by itself.
    """
    if style == NONE:
        return None
    if style == BARS:
        return PLAIN
    return style if style in SCENES or style in OWN else own


def may_attach(channel: object, guild: discord.Guild | None) -> bool:
    """Whether the bot can put a picture on a message in this channel."""
    if guild is None or guild.me is None or not hasattr(channel, "permissions_for"):
        return False
    return bool(channel.permissions_for(guild.me).attach_files)


async def avatar(member: discord.abc.User | None) -> bytes | None:
    """A member's picture, kept while it does not change; ``None`` when slow."""
    if member is None:
        return None
    key = str(getattr(member.display_avatar, "url", member.id))
    if key in _avatars:
        _avatars.move_to_end(key)
        return _avatars[key]
    try:
        data = await asyncio.wait_for(
            fetch_avatar_png(member),  # type: ignore[arg-type]
            timeout=AVATAR_SECONDS,
        )
    except asyncio.TimeoutError:
        return None
    if data is not None:
        _avatars[key] = data
        while len(_avatars) > _AVATARS_KEPT:
            _avatars.popitem(last=False)
    return data


async def draw(render: Callable[[], bytes | None]) -> bytes | None:
    """Draw away from the event loop; a failed picture is only a missing one."""
    try:
        return await asyncio.to_thread(render)
    except Exception:  # noqa: BLE001 — the text says the same
        logger.exception("pictures: drawing failed")
        return None


async def ranking(
    guild: discord.Guild,
    title: str,
    rows: Sequence[tuple[int, PictureRow]],
    scene: str,
) -> bytes | None:
    """The podium picture; ``rows`` are ``(user_id, row)``, best first."""
    faces = await asyncio.gather(
        *(
            avatar(resources.resolve_member(guild, user_id))
            for user_id, _ in rows[:_PODIUM]
        ),
    )
    drawn = [row for _, row in rows]
    for index, face in enumerate(faces):
        drawn[index] = replace(drawn[index], avatar=face)
    return await draw(lambda: render_ranking(title, drawn, scene))


__all__ = [
    "AUTO",
    "BARS",
    "CAPABILITY",
    "NONE",
    "SETTING",
    "STYLES",
    "SUBSYSTEM",
    "avatar",
    "draw",
    "is_style",
    "load_style",
    "may_attach",
    "may_choose",
    "ranking",
    "scene_for",
]

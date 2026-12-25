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
from utils.score_pictures import PictureRow, render_menu_banner, render_ranking

logger = logging.getLogger("bot.services.pictures")

SUBSYSTEM = "leaderboard"
SETTING = "picture_style"
CAPABILITY = "leaderboard.settings.configure"
AUTO = "auto"
BARS = "bars"
NONE = "none"
STYLES: tuple[str, ...] = (AUTO, *SCENES, BARS, NONE)

AVATAR_SECONDS = 2.0  # a slow picture host must not hold up a board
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


async def levels(guild_id: int, user_ids: Sequence[int]) -> dict[int, int]:
    """The level of each member who does not hide it; empty when it can't be read."""
    from services import score_service
    from utils import db

    try:
        hidden = await score_service.hidden_members(guild_id, "xp")
        shown = [user_id for user_id in user_ids if user_id not in hidden]
        rows = await asyncio.gather(*(db.get_xp(u, guild_id) for u in shown))
        return {
            user_id: db.level_progress(row["xp"])[0]
            for user_id, row in zip(shown, rows, strict=True)
        }
    except Exception as exc:  # noqa: BLE001 — the ranking is shown without levels
        logger.warning("pictures: levels left out: %s", type(exc).__name__)
        return {}


_banners: OrderedDict[tuple[str, str, str], bytes] = OrderedDict()


async def menu_banner(
    guild: discord.Guild,
    channel: object,
    title: str,
    line: str,
    own: str,
) -> bytes | None:
    """The picture above a menu, on the server's background or else on ``own``."""
    if not may_attach(channel, guild):
        return None
    scene = scene_for(await load_style(guild.id), own)
    if scene is None:
        return None
    key = (scene, title, line)
    if key in _banners:
        _banners.move_to_end(key)
        return _banners[key]
    data = await draw(lambda: render_menu_banner(title, line, scene))
    if data is not None:
        _banners[key] = data
        while len(_banners) > 60:
            _banners.popitem(last=False)
    return data


async def help_banner(guild: discord.Guild, channel: object) -> bytes | None:
    """The picture above Help: the name of the server."""
    return await menu_banner(
        guild,
        channel,
        guild.name,
        "What would you like to do?",
        "village",
    )


async def ranking(
    guild: discord.Guild,
    title: str,
    rows: Sequence[tuple[int, PictureRow]],
    scene: str,
) -> bytes | None:
    """The podium picture; ``rows`` are ``(user_id, row)``, best first."""
    faces = await asyncio.gather(
        *(avatar(resources.resolve_member(guild, user_id)) for user_id, _ in rows),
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
    "help_banner",
    "is_style",
    "levels",
    "load_style",
    "may_attach",
    "menu_banner",
    "may_choose",
    "ranking",
    "scene_for",
]

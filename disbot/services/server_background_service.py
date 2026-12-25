"""Backgrounds a server has made by the AI: kept, found again and removed.

A background is a scene like the ones the bot brings (:mod:`utils.scenes`), named
``own:<number>``. :func:`load` puts it where the drawing code looks, so rankings,
quizzes and member cards need not know the difference. A background that is gone
counts as not chosen; nothing breaks.
"""

from __future__ import annotations

import asyncio
import io
import logging
import re

from utils import scenes
from utils.db import server_backgrounds as db

logger = logging.getLogger("bot.services.server_backgrounds")

MOST = 3  # for each server; with the bot's own scenes this fills one Discord menu
MAX_NAME = 30
MAX_DESCRIPTION = 300
_KEY = re.compile(r"own:(\d{1,18})")
_SIDE = 960

_WISHES = (
    " A calm, wide background picture to put text on: the interesting parts along the "
    "edges, the middle quiet. No people, no text, no letters, no logos, no frame."
)


def is_key(value: object) -> bool:
    """Whether ``value`` names a server's own background."""
    return isinstance(value, str) and _KEY.fullmatch(value) is not None


def _number(key: str) -> int:
    found = _KEY.fullmatch(key)
    return int(found.group(1)) if found is not None else 0


def prompt_for(description: str) -> str:
    """What the picture model gets."""
    return " ".join(description.split())[:MAX_DESCRIPTION].rstrip(". ") + "." + _WISHES


def clean_name(name: str) -> str:
    """One short line, fit for a Discord menu."""
    return " ".join(name.split())[:MAX_NAME] or "Our background"


def _small(data: bytes) -> bytes:
    """The picture as it is kept: without metadata, about 200 KB."""
    from PIL import Image

    with Image.open(io.BytesIO(data)) as picture:
        out = io.BytesIO()
        picture.convert("RGB").resize((_SIDE, _SIDE)).save(
            out,
            format="JPEG",
            quality=80,
            optimize=True,
        )
    return out.getvalue()


async def shrink(data: bytes) -> bytes:
    return await asyncio.to_thread(_small, data)


async def load(guild_id: int, key: str) -> bool:
    """Make ``key`` ready to draw with; ``False`` when this server has no such one."""
    if not is_key(key):
        return False
    known = scenes.OWN.get(key)
    if known is not None:
        return known.guild_id == guild_id
    try:
        row = await db.get(guild_id, _number(key))
    except Exception as exc:  # noqa: BLE001 - a card is drawn on the standard one
        logger.warning("server background not read: %s", type(exc).__name__)
        return False
    if row is None:
        return False
    image = bytes(row["image"])
    scene = await asyncio.to_thread(
        scenes.from_picture,
        key,
        str(row["name"]),
        image,
        guild_id,
    )
    if scene is None:
        return False
    scenes.remember(scene)
    return True


async def of_server(guild_id: int) -> list[tuple[str, str]]:
    """``(key, name)`` of each background of this server, oldest first."""
    try:
        rows = await db.of_guild(guild_id)
    except Exception as exc:  # noqa: BLE001 - the bot's own scenes are still there
        logger.warning("server backgrounds not listed: %s", type(exc).__name__)
        return []
    return [(f"own:{row['background_id']}", str(row["name"])) for row in rows]


async def keep(guild_id: int, name: str, image: bytes, made_by: int) -> str | None:
    """Keep a picture that passed the checks; its key, or ``None`` when it is full."""
    number = await db.add(
        guild_id=guild_id,
        name=clean_name(name),
        image=image,
        made_by=made_by,
        most=MOST,
    )
    return f"own:{number}" if number is not None else None


async def remove(guild_id: int, key: str) -> bool:
    scenes.OWN.pop(key, None)
    return await db.delete(guild_id, _number(key))


async def forget_guild(guild_id: int) -> int:
    for key in [k for k, scene in scenes.OWN.items() if scene.guild_id == guild_id]:
        scenes.OWN.pop(key, None)
    return await db.delete_backgrounds_of_guild(guild_id)


__all__ = [
    "MAX_DESCRIPTION",
    "MAX_NAME",
    "MOST",
    "clean_name",
    "forget_guild",
    "is_key",
    "keep",
    "load",
    "of_server",
    "prompt_for",
    "remove",
    "shrink",
]

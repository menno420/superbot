"""A portrait by the AI for a member's own SuperBot card. A trial.

It never touches the Discord profile picture: a bot cannot change that. The member
describes an invented character, sees the picture alone and decides. One is kept for
each member and server; the words are not. Others can report it, which hides it until
staff decide, and staff can remove it at any time.

The pictures go through the same gateway, safety checks and daily limits as
``/imagine``, plus the question in :mod:`core.runtime.ai.image_people`.
"""

from __future__ import annotations

import asyncio
import io
import logging
from collections import OrderedDict
from dataclasses import dataclass

from core.runtime.ai.feature_flags import portrait_generation_enabled
from services import ai_gateway
from services.adventure.modes import calm_picture_level
from utils.db import member_portraits as db

logger = logging.getLogger("bot.services.portraits")

#: Everywhere as a trial since 2026-12-26 (owner), for members who are not brand new.
MIN_LEVEL = 5
DEFAULT_ON = True

MAX_DESCRIPTION = 200
_SIDE = 512
_KEPT = 64

_WISHES = (
    " One invented character, head and shoulders, centred, looking at the viewer, "
    "friendly, fully clothed adult or creature, painted storybook style, plain soft "
    "background. Not a photo. No text, no letters, no logos, no frame."
)


@dataclass(frozen=True)
class Portrait:
    image: bytes
    reported: bool = False


_known: OrderedDict[tuple[int, int], Portrait | None] = OrderedDict()


async def is_on(guild_id: int) -> bool:
    """Whether this server has portraits; admins can switch them off. Unsure is no."""
    if not portrait_generation_enabled():
        return False
    try:
        from services.settings_resolution import resolve_value

        return bool(await resolve_value(guild_id, "utility", "portraits"))
    except Exception as exc:  # noqa: BLE001 - the card has the Discord picture
        logger.warning("portrait setting not read: %s", type(exc).__name__)
        return False


async def level_of(guild_id: int, user_id: int) -> int:
    from utils import db as bot_db

    row = await bot_db.get_xp(user_id, guild_id)
    return int(bot_db.level_progress(row["xp"])[0])


async def ai_is_on(guild_id: int) -> bool:
    """Whether the AI may work in this server; without it none can be made."""
    from utils.db import ai

    try:
        return bool((await ai.get_guild_policy(guild_id) or {}).get("enabled"))
    except Exception as exc:  # noqa: BLE001 - making one asks again and says why
        logger.warning("AI policy not read: %s", type(exc).__name__)
        return True


def clean(description: str) -> str:
    return " ".join(description.split())[:MAX_DESCRIPTION].rstrip(". ")


def _small(data: bytes) -> bytes:
    """The picture as it is kept: without metadata, well under 100 KB."""
    from PIL import Image

    with Image.open(io.BytesIO(data)) as picture:
        out = io.BytesIO()
        picture.convert("RGB").resize((_SIDE, _SIDE)).save(
            out, format="JPEG", quality=85, optimize=True
        )
    return out.getvalue()


async def make(
    *, request_id: int, guild_id: int, user_id: int, description: str
) -> ai_gateway.ImageResult | bytes:
    """The picture, or why there is none. Nothing is kept."""
    if not await is_on(guild_id):
        return ai_gateway.ImageResult("guild_restricted")
    if await level_of(guild_id, user_id) < MIN_LEVEL:
        return ai_gateway.ImageResult("low_level")
    character = clean(description)
    if not character:
        return ai_gateway.ImageResult("invalid_prompt")
    result = await ai_gateway.execute_image(
        ai_gateway.ImageRequest(
            request_id=request_id,
            guild_id=guild_id,
            user_id=user_id,
            profile=ai_gateway.ImageProfile.QUALITY,
            prompt=f"{character}.{_WISHES}",
            character=character,
            level=await calm_picture_level(guild_id),
        ),
    )
    if result.status != "success" or result.image is None:
        return result
    return await asyncio.to_thread(_small, result.image.data)


async def _load(guild_id: int, user_id: int) -> Portrait | None:
    key = (guild_id, user_id)
    if key in _known:
        _known.move_to_end(key)
        return _known[key]
    row = await db.get(guild_id, user_id)
    found = (
        Portrait(bytes(row["image"]), row["reported_by"] is not None) if row else None
    )
    _known[key] = found
    while len(_known) > _KEPT:
        _known.popitem(last=False)
    return found


async def of(guild_id: int, user_id: int) -> Portrait | None:
    """The kept portrait, reported or not; ``None`` when off or unreadable."""
    if not await is_on(guild_id):
        return None
    try:
        return await _load(guild_id, user_id)
    except Exception as exc:  # noqa: BLE001 - the card has the Discord picture
        logger.warning("portrait not read: %s", type(exc).__name__)
        return None


async def for_card(guild_id: int, user_id: int) -> bytes | None:
    """What a card may show. A reported one is shown to nobody."""
    found = await of(guild_id, user_id)
    return found.image if found is not None and not found.reported else None


async def keep(guild_id: int, user_id: int, image: bytes) -> bool:
    """``False`` when it is off, or the last one waits for staff."""
    if not await is_on(guild_id):
        return False
    try:
        return await db.put(guild_id, user_id, image)
    finally:
        _known.pop((guild_id, user_id), None)


async def report(guild_id: int, user_id: int, by: int) -> bool:
    try:
        return await db.set_report(guild_id, user_id, by)
    finally:
        _known.pop((guild_id, user_id), None)


async def approve(guild_id: int, user_id: int) -> bool:
    """Staff looked at a reported one and it may be shown again."""
    try:
        return await db.set_report(guild_id, user_id, None)
    finally:
        _known.pop((guild_id, user_id), None)


async def remove(guild_id: int, user_id: int) -> bool:
    """Also when the trial is off, so nothing can get stuck."""
    try:
        return await db.delete(guild_id, user_id)
    finally:
        _known.pop((guild_id, user_id), None)


async def forget_guild(guild_id: int) -> int:
    for key in [key for key in _known if key[0] == guild_id]:
        _known.pop(key, None)
    return await db.delete_portraits_of_guild(guild_id)


__all__ = [
    "DEFAULT_ON",
    "MAX_DESCRIPTION",
    "MIN_LEVEL",
    "Portrait",
    "ai_is_on",
    "approve",
    "clean",
    "for_card",
    "forget_guild",
    "is_on",
    "keep",
    "level_of",
    "make",
    "of",
    "remove",
    "report",
]

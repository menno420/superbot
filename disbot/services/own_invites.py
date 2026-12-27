"""Whether the invite links in a message all lead to the server it was sent in.

A server can let links to itself stay while other invite links are filtered
(:mod:`services.message_filters`, ``own_invites``). Only Discord knows where a link leads,
so the bot asks, and remembers the answer for a while. Any doubt — a link that expired, an
answer that takes too long, an address that is not quite an invite — counts as a link to
another server: then the filter does what it always did.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Any

import discord

from services.automod_service import find_invite

logger = logging.getLogger("bot.services.own_invites")

#: A whole code, and nothing stuck to it that could make it another one.
_LINK = re.compile(
    r"(?:discord\.gg|discord(?:app)?\.com/invite)/([A-Za-z0-9-]+)"
    r"(?=[\s)>\].,!?*_|'\":;]|$)",
    re.IGNORECASE,
)
MAX_LINKS = 3
WAIT_SECONDS = 3.0
REMEMBER_SECONDS = 600.0
_MAX_REMEMBERED = 1000

#: code → (the server it leads to or ``None``, when it was asked)
_known: dict[str, tuple[int | None, float]] = {}


def reset_for_tests() -> None:
    _known.clear()


async def _leads_to(bot: Any, code: str) -> int | None:
    """The id of the server behind *code*, or ``None`` when that is not known."""
    now = time.monotonic()
    found = _known.get(code)
    if found is not None and now - found[1] < REMEMBER_SECONDS:
        return found[0]
    try:
        invite = await asyncio.wait_for(
            bot.fetch_invite(code, with_counts=False), WAIT_SECONDS
        )
        server = getattr(invite.guild, "id", None)
    except discord.NotFound:
        server = None
    except Exception as exc:  # noqa: BLE001 — no answer: not remembered, asked again
        logger.info("own_invites: no answer for an invite: %s", type(exc).__name__)
        return None
    if len(_known) >= _MAX_REMEMBERED:
        _known.clear()
    _known[code] = (server, now)
    return server


async def only_to_this_server(bot: Any, guild_id: int, content: str) -> bool:
    """Whether *content* has invite links, and every one leads to server *guild_id*."""
    codes = set(_LINK.findall(content))
    if not codes or len(codes) > MAX_LINKS:
        return False
    if find_invite(_LINK.sub(" ", content)):
        return False  # something is left that looks like an invite, but can't be asked
    for code in codes:
        if await _leads_to(bot, code) != guild_id:
            return False
    return True


__all__ = ["only_to_this_server"]

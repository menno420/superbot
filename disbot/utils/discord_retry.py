"""Try a Discord call again when the connection drops.

discord.py retries a reset connection only for the error numbers of macOS and
Windows (54, 10054). On Linux, where the bot runs, it is 104 and the call fails
with ``aiohttp.ClientOSError``, which is not a ``discord.HTTPException``. Seen
live on 2026-12-23.

Only for calls that may safely run twice, because Discord may have handled the
lost one: an edit, setting permissions, or a send with a fixed ``nonce``
(discord.py sends ``enforce_nonce``, so Discord returns the first message).
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

import aiohttp
import discord

T = TypeVar("T")

CONNECTION_ERRORS: tuple[type[Exception], ...] = (
    aiohttp.ClientError,
    asyncio.TimeoutError,
    discord.DiscordServerError,
)
#: Everything a Discord call can fail with, connection included.
DISCORD_ERRORS: tuple[type[Exception], ...] = (
    discord.HTTPException,
    *CONNECTION_ERRORS,
)
RETRY_SECONDS: tuple[float, ...] = (1, 5, 15)


async def retry_connection(call: Callable[[], Awaitable[T]]) -> T:
    """Await ``call()``; on a dropped connection wait and call it again.

    ``call`` runs anew every time, so it can read fresh data. The last error
    is raised when every try failed.
    """
    for wait in RETRY_SECONDS:
        try:
            return await call()
        except CONNECTION_ERRORS:
            await asyncio.sleep(wait)
    return await call()

"""Reading each guild's saved counting state into the cog."""

from __future__ import annotations

import logging

from utils import db

logger = logging.getLogger("bot.cogs.counting")


async def ensure_loaded(cog, guild_id_str: str) -> None:
    """Read one guild's saved counting state, once.

    Every path that changes the state calls this first: saving writes the
    guild's whole state, so starting a game on top of an unread one would
    erase the games already saved.  A failed read raises.
    """
    if guild_id_str in cog.count_data:
        return
    state = await db.get_counting_state(int(guild_id_str))
    # Another caller may have loaded (and changed) it while this one read.
    cog.count_data.setdefault(guild_id_str, state)


async def load_all(cog) -> None:
    """Load every guild at boot; one that fails is retried on its next use."""
    await cog.bot.wait_until_ready()
    for guild in cog.bot.guilds:
        try:
            await ensure_loaded(cog, str(guild.id))
        except Exception:  # noqa: BLE001 — one guild must not stop the rest
            logger.exception("counting: could not load guild=%s", guild.id)

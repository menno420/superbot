"""RPS tournament helper functions (S4.6).

Module-level helpers extracted from ``cogs/rps_tournament_cog.py``:

  add_player_to_db        — idempotent rps_players row insert
  update_player_stats     — schedule async stat update
  create_match_channel    — PvP tournament private channel
  create_bot_match_channel — bot-vs-player private channel
  clear_stale_tournament_flag — on-startup ACTIVE_TOURNAMENT sweep

None reference cog instance state — they take what they need as
arguments.  Failure-handling logs and swallows so the cog's
high-level flow is not interrupted by transient Discord errors.
"""

from __future__ import annotations

import logging
from collections.abc import Container

import discord
from aiohttp import ClientError
from discord.ext import commands

from core.runtime import tasks
from services import score_service, tournament_state_service
from utils import db as global_db
from utils.channels import create_private_channel

logger = logging.getLogger("bot")

TOURNAMENT_CATEGORY = "RPS Tournaments"
BOT_MATCH_CATEGORY = "RPS Bot Matches"


# ---------------------------------------------------------------------------
# Player stat helpers
# ---------------------------------------------------------------------------


async def add_player_to_db(user, guild_id: int) -> None:
    """Idempotent insert into the rps_players stats table.

    PR R1: ``guild_id`` required.  rps_players' PK is
    ``(user_id, guild_id)`` since migration 005; defaulting to 0 made
    every guild's stats collide at the same row.
    """
    try:
        await global_db.rps_ensure_player(user.id, guild_id, user.display_name)
    except Exception as e:
        logger.exception("Error adding RPS player to database: %s", e)


def update_player_stats(player, result: str) -> None:
    """Schedule an async stats update without blocking the event loop.

    PR R1: derives ``guild_id`` from ``player.guild`` and passes it
    through so ``rps_update_stat`` writes to the correct guild row.
    Players passed in here always come from a guild context (bot
    matches and tournament matches both originate in guild channels)
    so ``player.guild`` is non-None.
    """
    guild = getattr(player, "guild", None)
    if guild is None:
        logger.warning(
            "update_player_stats: player=%s has no guild context; skipping stat update",
            player.id,
        )
        return
    tasks.spawn(
        f"rps:stat:{player.id}",
        _async_update_stat(player.id, guild.id, result),
    )


async def _async_update_stat(user_id: int, guild_id: int, result: str) -> None:
    try:
        await global_db.rps_update_stat(user_id, guild_id, result)
        if result == "win":
            await score_service.add(guild_id, user_id, score_service.RPS)
    except Exception as e:
        logger.exception("Error updating RPS player stats: %s", e)


# ---------------------------------------------------------------------------
# Channel helpers
# ---------------------------------------------------------------------------


async def _make_channel(guild, name, members, category) -> discord.TextChannel | None:
    try:
        return await create_private_channel(guild, name, members, category)
    except (discord.HTTPException, OSError, ClientError) as exc:
        logger.warning("RPS: no match channel in guild %s: %s", guild.id, exc)
        return None


async def create_match_channel(guild, player1, player2) -> discord.TextChannel | None:
    """A private channel for a tournament match, or ``None`` if that fails."""
    return await _make_channel(
        guild,
        f"rps-{player1.display_name}-vs-{player2.display_name}",
        [player1, player2],
        TOURNAMENT_CATEGORY,
    )


async def create_bot_match_channel(guild, player) -> discord.TextChannel | None:
    """A private channel for a match against the bot, or ``None`` if that fails."""
    return await _make_channel(
        guild,
        f"rps-{player.display_name}-vs-bot",
        [player],
        BOT_MATCH_CATEGORY,
    )


# ---------------------------------------------------------------------------
# Startup tasks
# ---------------------------------------------------------------------------


async def clear_stale_tournament_flag(
    bot: commands.Bot, running: Container[int]
) -> None:
    """Reset ACTIVE_TOURNAMENT for any guild where it was left as 'rps'.

    Called once at cog_load to recover from a crash that left the
    flag set without an active in-memory tournament.
    """
    await bot.wait_until_ready()
    for guild in bot.guilds:
        async with tournament_state_service.activation_lock(guild.id):
            flag = await tournament_state_service.get_active(guild.id)
            if flag == "rps" and guild.id not in running:
                await tournament_state_service.clear_active(guild.id)

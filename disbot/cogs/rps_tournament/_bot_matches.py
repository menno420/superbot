"""RPS bot-match command + on-message handler (S4.6).

Extracted from ``cogs/rps_tournament_cog.py``.  Module-level state
(``_bot_matches``) is initialised by the
cog's ``__init__`` (via :func:`reset_state`) and cleared by
``cog_unload`` so cog-reload semantics match the pre-extraction
layout — a reload starts with empty bot-match state, same as before.

The functions take the discord.py ctx/message/bot as parameters
rather than the cog instance so they're testable without a fully-
initialised RPSTournamentCog.  The cog method bodies that delegate
here pass through the inputs they receive from discord.py.
"""

from __future__ import annotations

import asyncio
import logging
import random

import discord

from cogs.rps_tournament._helpers import (
    create_bot_match_channel,
    update_player_stats,
)
from core.runtime import resources, tasks
from core.runtime.permission_checks import member_has_admin_or_owner
from utils.channels import delete_later
from utils.rps_rules import (
    determine_winner,
    find_variation,
    label,
    normalize_move,
    tell,
    variation,
    variation_names,
)

logger = logging.getLogger("bot")

IDLE_SECONDS = 600


# ---------------------------------------------------------------------------
# Module-level state (cog lifecycle owns initialization + teardown)
# ---------------------------------------------------------------------------

# One match per channel: a member can play in two servers at the same time.
_bot_matches: dict[int, dict] = {}
# (guild, player) whose match channel is still being made.
_opening: set[tuple[int, int]] = set()


def reset_state() -> None:
    """Clear bot-match state.  Called from cog ``__init__`` and ``cog_unload``.

    Preserves the pre-extraction "reload wipes state" behavior.
    """
    _bot_matches.clear()
    _opening.clear()


# ---------------------------------------------------------------------------
# !rpsbot — start bot matches for one or more players
# ---------------------------------------------------------------------------


async def run_rps_bot_command(
    ctx,
    default_mode: str,
    default_best_of: int,
    mode: str | None,
    best_of: int | None,
    members_or_roles: tuple,
) -> None:
    """Body of the ``!rpsbot`` command.

    Resolves players from the provided members/roles (or ``ctx.author``
    if empty), creates one private channel per player, and seeds the
    in-memory bot-match state.
    """
    if mode is None:
        mode = default_mode
    chosen = find_variation(mode)
    if chosen is None:
        await ctx.send(f"There is no such variation. Choose from {variation_names()}.")
        return
    mode = chosen.key

    if best_of is None:
        best_of = default_best_of
    if best_of % 2 == 0 or best_of < 1:
        await ctx.send(
            "Please provide an odd positive integer for the number of rounds.",
        )
        return

    players = []
    if members_or_roles:
        for item in members_or_roles:
            member = None
            if isinstance(item, discord.Member):
                member = item
            elif isinstance(item, str):
                # Try to get member by username/nickname/display-name
                member = resources.resolve_member_by_name(ctx.guild, item)
            elif isinstance(item, discord.Role):
                players.extend(item.members)
                continue
            if member:
                players.append(member)
    else:
        players.append(ctx.author)

    if any(p.id != ctx.author.id for p in players) and not member_has_admin_or_owner(
        ctx.author
    ):
        await ctx.send("Only an admin can start a match for somebody else.")
        return

    for player in {p.id: p for p in players if not p.bot}.values():
        seat = (ctx.guild.id, player.id)
        if seat in _opening or any(
            (m["guild_id"], m["player_id"]) == seat for m in _bot_matches.values()
        ):
            await ctx.send(f"{player.display_name} is already playing the bot.")
            continue
        _opening.add(seat)  # before the first await
        try:
            match_channel = await create_bot_match_channel(ctx.guild, player)
        except BaseException:
            _opening.discard(seat)
            raise
        if match_channel is None:
            _opening.discard(seat)
            await ctx.send(
                f"I could not make a match channel for {player.display_name}. "
                "I need the Manage Channels permission for that.",
            )
            continue

        _bot_matches[match_channel.id] = {
            "guild_id": ctx.guild.id,
            "player_id": player.id,
            "wins": 0,
            "bot_wins": 0,
            "best_of": best_of,
            "mode": mode,
        }
        _opening.discard(seat)
        _wind(match_channel)

        await match_channel.send(
            f"{player.mention} vs **Bot**\n"
            f"**{chosen.title}**, best of {best_of}.\n"
            f"Type your choice: {', '.join(label(m) for m in chosen.moves)}.",
        )
        await ctx.send(f"🎮 The match is in {match_channel.mention}.")


# ---------------------------------------------------------------------------
# Bot-match move handler (called from cog.on_message)
# ---------------------------------------------------------------------------


def channel_is_bot_match(channel_id: int) -> bool:
    """Whether the given channel hosts an active bot match."""
    return channel_id in _bot_matches


def _wind(channel: discord.TextChannel) -> None:
    """Start the clock for the next move again."""
    match = _bot_matches[channel.id]
    tasks.cancel_other(match.get("clock"))
    match["clock"] = tasks.spawn(f"rps:bot_match:{channel.id}", _run_out(channel))


async def _run_out(channel: discord.TextChannel) -> None:
    await asyncio.sleep(IDLE_SECONDS)
    if _bot_matches.pop(channel.id, None) is None:
        return
    tasks.spawn(f"rps:delete:{channel.id}", delete_later(channel))
    await channel.send("⏳ Nobody moved for a while, so this match is over.")


def _end(channel: discord.abc.GuildChannel) -> None:
    """Forget the match now; its channel stays five minutes to read back."""
    match = _bot_matches.pop(channel.id, None)
    if match is not None:
        tasks.cancel_other(match.get("clock"))
        tasks.spawn(f"rps:delete:{channel.id}", delete_later(channel))


async def handle_bot_match_move(message: discord.Message) -> None:
    """Handle a move typed in a bot-match channel.

    Mirrors the pre-extraction ``handle_bot_match_move`` body — pulls
    the player's match record, normalises the move, plays the bot,
    updates wins/losses, and ends the match when either side hits the
    required win count.

    Bot matches only run in guild text channels (the channel id is
    in ``_bot_matches``, populated by ``create_bot_match_channel``
    which always creates a guild channel).  The isinstance narrow is
    defensive — a DM cannot have its channel id in the set, so this
    is also a static-type narrow for mypy.
    """
    player = message.author
    if not isinstance(player, discord.Member):
        return
    match = _bot_matches.get(message.channel.id)
    if not match or match["player_id"] != player.id:
        return

    required_wins = (match["best_of"] // 2) + 1
    move = normalize_move(message.content, match["mode"])
    if move is None:
        await message.channel.send(
            f"{player.mention}, choose from "
            f"{', '.join(label(m) for m in variation(match['mode']).moves)}.",
        )
        return

    bot_move = random.choice(variation(match["mode"]).moves)
    winner = determine_winner(move, bot_move, match["mode"])
    if winner == 0:
        told = "It's a tie!"
        update_player_stats(player, "tie")
    elif winner == 1:
        match["wins"] += 1
        told = f"{player.mention} wins this round!"
        update_player_stats(player, "win")
    else:
        match["bot_wins"] += 1
        told = "Bot wins this round!"
        update_player_stats(player, "loss")

    # The match ends before the first message, so a quick second move is not
    # played in a match that is already won.
    if match["wins"] >= required_wins:
        after = f"{player.mention} wins the match against the bot!"
        _end(message.channel)  # type: ignore[arg-type]
    elif match["bot_wins"] >= required_wins:
        after = "Bot wins the match!"
        _end(message.channel)  # type: ignore[arg-type]
    else:
        after = "Type your next choice."
        _wind(message.channel)  # type: ignore[arg-type]
    await message.channel.send(
        f"Bot: {label(bot_move)}. {tell(move, bot_move, match['mode'])}. {told}\n"
        f"{after}",
    )

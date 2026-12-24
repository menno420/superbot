"""Puts a stored adventure on its Discord messages.

The database is the game; a message is a picture of it. :meth:`Painter.paint`
looks at what is stored and brings the messages up to date. It may fail or be
cut off at any point: the clock sees that ``shown`` is behind and calls it again.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import discord

from core.runtime import guild_resources
from services import adventure_service as service
from services.adventure_service import ACTIVE, FINISHED, LOBBY, Game
from utils.discord_retry import DISCORD_ERRORS
from views.adventure.render import (
    NO_PINGS,
    lobby_buttons,
    lobby_embed,
    turn_buttons,
    turn_embed,
    turned_page,
)

logger = logging.getLogger("bot.views.adventure")


class PlaceGoneError(Exception):
    """The channel of an adventure is gone, or closed to the bot."""


class Painter:
    """One per bot; it paints one adventure at a time."""

    def __init__(self, bot: Any) -> None:
        self.bot = bot
        self._locks: dict[int, asyncio.Lock] = {}

    async def paint(self, adventure_id: int) -> None:
        lock = self._locks.setdefault(adventure_id, asyncio.Lock())
        async with lock:
            game = await service.get(adventure_id)
            if game is None or game.shown >= game.revision:
                return
            try:
                await self._paint(game)
            except (PlaceGoneError, discord.Forbidden) as exc:
                logger.info("adventure: #%s has no place: %s", game.id, exc)
                if game.is_open:
                    await service.give_up(game.id, "I can't use its channel any more.")
                    game = await service.get(adventure_id) or game
                await service.mark_shown(game, game.message_id)
            except DISCORD_ERRORS as exc:
                logger.warning("adventure: #%s not painted: %s", game.id, exc)
        if not game.is_open:
            self._locks.pop(adventure_id, None)

    async def _paint(self, game: Game) -> None:
        if self.bot.get_guild(game.guild_id) is None:
            return  # Discord is away; the clock comes back to it
        if game.state is None:
            await self._paint_lobby(game)
            await service.mark_shown(game, None)
            return
        is_first = game.message_id is None
        if is_first and game.thread_id is None:
            game.thread_id = await self._open_thread(game)
        if is_first or not game.is_open:
            # Before the turn: if Discord refuses it, all of this is done again.
            await self._paint_lobby(game)
        await service.mark_shown(game, await self._paint_turn(game))

    async def _place(self, place_id: int) -> Any:
        """A channel or thread; an archived thread is not in the cache."""
        found = self.bot.get_channel(place_id)
        if found is None:
            try:
                found = await self.bot.fetch_channel(place_id)
            except discord.NotFound as exc:
                raise PlaceGoneError(place_id) from exc
        return found

    async def _paint_lobby(self, game: Game) -> None:
        if game.lobby_id is None:
            return
        channel = await self._place(game.channel_id)
        view = lobby_buttons(game)
        try:
            await channel.get_partial_message(game.lobby_id).edit(
                embed=lobby_embed(game),
                view=view,
                allowed_mentions=NO_PINGS,
            )
        except discord.NotFound:
            if game.status == LOBBY:
                raise PlaceGoneError("the invitation was deleted") from None
        finally:
            _hand_to_router(view)

    async def _open_thread(self, game: Game) -> int | None:
        """A thread under the invitation keeps the channel tidy."""
        channel = await self._place(game.channel_id)
        if (
            not isinstance(channel, discord.TextChannel)
            or game.lobby_id is None
            or game.story is None
        ):
            return None
        thread = await guild_resources.open_thread(
            channel,
            game.lobby_id,
            game.story.title,
        )
        if thread is None:
            return None
        await service.set_thread(game.id, thread.id)
        return int(thread.id)

    async def _paint_turn(self, game: Game) -> int:
        """The rounds of one fight share a message; a new scene gets its own."""
        place = await self._place(game.thread_id or game.channel_id)
        assert game.state is not None  # noqa: S101 — the caller looked
        deeds = await service.deeds(game.id) if game.status == FINISHED else None
        embed, view = turn_embed(game, deeds), turn_buttons(game)
        is_new_scene = game.shown_scene != game.state.scene
        try:
            if game.message_id is not None and not is_new_scene:
                try:
                    await place.get_partial_message(game.message_id).edit(
                        embed=embed,
                        view=view,
                        allowed_mentions=NO_PINGS,
                    )
                    return game.message_id
                except discord.NotFound:
                    pass  # somebody deleted it: post it again
            sent = await place.send(**self._first_words(game), embed=embed, view=view)
        finally:
            _hand_to_router(view)
        if game.message_id is not None:
            await self._retire(place, game.message_id)
        return int(sent.id)

    def _first_words(self, game: Game) -> dict[str, Any]:
        """The first message calls the party, which also adds them to the thread."""
        if game.message_id is not None or game.status != ACTIVE:
            return {"allowed_mentions": NO_PINGS}
        users = [discord.Object(player.user_id) for player in game.party]
        return {
            "content": " ".join(f"<@{user.id}>" for user in users),
            "allowed_mentions": discord.AllowedMentions(
                everyone=False,
                roles=False,
                users=users,
            ),
        }

    async def _retire(self, place: Any, message_id: int) -> None:
        """Take the buttons and the clock off a page that was turned."""
        page = place.get_partial_message(message_id)
        changes: dict[str, Any] = {"view": None}
        try:
            changes["embed"] = turned_page((await page.fetch()).embeds[0])
        except (*DISCORD_ERRORS, IndexError):
            pass  # the buttons matter most
        try:
            await page.edit(**changes)
        except DISCORD_ERRORS as exc:
            logger.info("adventure: old page %s kept its buttons: %s", message_id, exc)


def _hand_to_router(view: discord.ui.View | None) -> None:
    """The router handles these presses, so discord.py need not remember them."""
    if view is not None:
        view.stop()


__all__ = ["Painter", "PlaceGoneError"]

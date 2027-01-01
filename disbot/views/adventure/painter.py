"""Puts a stored adventure on its Discord messages.

The database is the game; a message is a picture of it. :meth:`Painter.paint`
looks at what is stored and brings the messages up to date. It may fail or be
cut off at any point: the clock sees that ``shown`` is behind and calls it again.
"""

from __future__ import annotations

import asyncio
import io
import logging
from typing import Any

import discord

from core.runtime import guild_resources, tasks, usage
from services import adventure_service as service
from services.adventure import director, illustrations, listener, rules, storyteller
from services.adventure_service import ACTIVE, FINISHED, LOBBY, Game
from services.ai_gateway import GeneratedImage, PictureLevel, adventure_images_admitted
from utils.discord_retry import DISCORD_ERRORS
from views.adventure.render import (
    NO_PINGS,
    event_text,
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
        self._asked: dict[int, int] = {}  # the last turn the AI was asked to tell
        self._directed: dict[int, str] = {}  # the last scene it was asked to direct
        # The level of the picture on show; empty after a restart.
        self._pictured: dict[int, PictureLevel | None] = {}

    async def paint(self, adventure_id: int) -> None:
        lock = self._locks.setdefault(adventure_id, asyncio.Lock())
        async with lock:
            try:
                game = await service.get(adventure_id)
            except service.AdventureError as exc:  # an unreadable save stays as it is
                logger.warning("adventure: #%s not painted: %s", adventure_id, exc)
                return
            if game is None or game.shown >= game.revision:
                return
            try:
                await self._paint(game)
            except (PlaceGoneError, discord.Forbidden) as exc:
                if not self.guild_available(game.guild_id):
                    return
                logger.info("adventure: #%s has no place: %s", game.id, exc)
                if game.is_open:
                    await service.give_up(game.id, "I can't use its channel any more.")
                    game = await service.get(adventure_id) or game
                await service.mark_shown(game, game.message_id)
            except DISCORD_ERRORS as exc:
                logger.warning("adventure: #%s not painted: %s", game.id, exc)
        if not game.is_open:
            self._forget(adventure_id)

    def _forget(self, adventure_id: int) -> None:
        self._locks.pop(adventure_id, None)
        self._asked.pop(adventure_id, None)
        self._directed.pop(adventure_id, None)
        self._pictured.pop(adventure_id, None)

    def guild_available(self, guild_id: int) -> bool:
        """Discord retains the guild object during a temporary outage."""
        guild = self.bot.get_guild(guild_id)
        return guild is not None and guild.unavailable is not True

    async def _paint(self, game: Game) -> None:
        if not self.guild_available(game.guild_id):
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
        message_id, lacks_picture = await self._paint_turn(game)
        await service.mark_shown(game, message_id)
        self._ask_director(game)
        if lacks_picture and adventure_images_admitted(game.guild_id):
            # After the scene is on show, and apart from it: nobody waits for it.
            tasks.spawn(
                "adventure:picture",
                self._add_picture(game.id, game.state.scene),
            )
        turn = game.state.turn - 1
        if turn and not game.told and self._asked.get(game.id) != turn:
            # Once for each turn, also after the page is there: it can't delay it.
            self._asked[game.id] = turn
            tasks.spawn("adventure:tell", self._retell(game, turn))

    def _ask_director(self, game: Game) -> None:
        """Ask once for each scene with a menu, while the party is still there."""
        story, state = game.story, game.state
        if (
            game.status != ACTIVE
            or story is None
            or state is None
            or not game.can_go_on
            or state.planned
            or self._directed.get(game.id) == state.scene
            or not rules.menu(story, state)
        ):
            return
        self._directed[game.id] = state.scene
        tasks.spawn("adventure:direct", director.direct(game.id, state.scene))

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

    async def _paint_turn(self, game: Game) -> tuple[int, bool]:
        """The rounds of one fight share a message; a new scene gets its own.

        Also says whether the message still lacks the picture of its scene. An edit
        leaves the picture alone, unless the server chose a tamer level meanwhile.
        """
        place = await self._place(game.thread_id or game.channel_id)
        assert game.state is not None  # noqa: S101 — the caller looked
        deeds = await service.deeds(game.id) if game.status == FINISHED else None
        embed = turn_embed(game, deeds)
        view = turn_buttons(game, can_type=await listener.is_on(game))
        is_new_scene = game.shown_scene != game.state.scene
        try:
            if game.message_id is not None and not is_new_scene:
                try:
                    swap, lacks_picture, level = await self._tamer_picture(game, place)
                    await place.get_partial_message(game.message_id).edit(
                        embed=embed,
                        view=view,
                        allowed_mentions=NO_PINGS,
                        **swap,
                    )
                    # Only now: after a failed edit the old picture is still there.
                    self._pictured[game.id] = level
                    return game.message_id, lacks_picture
                except discord.NotFound:
                    pass  # somebody deleted it: post it again
            picture = await illustrations.stored(game)
            self._pictured[game.id] = await illustrations.level_of(game)
            may_show = _may_show_pictures(place)
            words = self._first_words(game)
            if picture is not None and may_show:
                with usage.bind(
                    _picture_scope(game.guild_id, game.id, game.state.scene)
                ):
                    usage.record("task", "image.adventure", "cached")
                    sent = await _send_with(place, picture, words, embed, view)
            else:
                sent = await place.send(**words, embed=embed, view=view)
        finally:
            _hand_to_router(view)
        if game.message_id is not None:
            await self._retire(place, game.message_id)
        return int(sent.id), picture is None and may_show

    async def _tamer_picture(
        self, game: Game, place: Any
    ) -> tuple[dict[str, Any], bool, PictureLevel | None]:
        """What an edit changes about the picture, whether one must be made, and its level.

        After a restart nobody knows the level of the picture on show, so it is
        replaced once.
        """
        shown = self._pictured.get(game.id)
        if not adventure_images_admitted(game.guild_id) or not _may_show_pictures(
            place
        ):
            return {}, False, shown
        now = await illustrations.level_of(game)
        if now is None or (shown is not None and shown.rank <= now.rank):
            return {}, False, shown
        picture = await illustrations.stored(game)
        files = [_file(picture)] if picture is not None else []
        return {"attachments": files}, picture is None, now

    async def _add_picture(self, adventure_id: int, scene_key: str) -> None:
        """Have the picture made, and add it if the scene is still on show."""
        picture = await illustrations.make(adventure_id, scene_key)
        if picture is None:
            return
        async with self._locks.setdefault(adventure_id, asyncio.Lock()):
            game = await service.get(adventure_id)
            if game is None or not illustrations.shows(game, scene_key):
                return
            try:
                place = await self._place(game.thread_id or game.channel_id)
                with (
                    usage.bind(_picture_scope(game.guild_id, adventure_id, scene_key)),
                    usage.observe("delivery", "image.adventure"),
                ):
                    await place.get_partial_message(game.message_id).edit(
                        attachments=[_file(picture)],
                        allowed_mentions=NO_PINGS,
                    )
                self._pictured[adventure_id] = await illustrations.level_of(game)
            except (PlaceGoneError, *DISCORD_ERRORS) as exc:
                logger.info("adventure: #%s got no picture: %s", adventure_id, exc)
        if not game.is_open:
            self._locks.pop(adventure_id, None)

    async def _retell(self, seen: Game, turn: int) -> None:
        """Have the AI tell a turn, and show that if the turn is still on show."""
        if seen.story is None or seen.state is None:
            return
        adventure_id = seen.id
        lines = event_text(seen.state.events, seen.story)
        if await storyteller.tell(adventure_id, turn, lines) is None:
            return
        async with self._locks.setdefault(adventure_id, asyncio.Lock()):
            game = await service.get(adventure_id)
            if (
                game is None
                or game.message_id is None
                or game.state is None
                or game.state.turn != turn + 1
                or game.shown_scene != game.state.scene
                or not game.told
            ):
                return
            deeds = await service.deeds(game.id) if game.status == FINISHED else None
            try:
                place = await self._place(game.thread_id or game.channel_id)
                await place.get_partial_message(game.message_id).edit(
                    embed=turn_embed(game, deeds),
                    allowed_mentions=NO_PINGS,
                )
            except (PlaceGoneError, *DISCORD_ERRORS) as exc:
                logger.info("adventure: #%s keeps its text: %s", adventure_id, exc)
        if not game.is_open:
            self._forget(adventure_id)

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


def _picture_scope(guild_id: int, adventure_id: int, scene_key: str) -> usage.Scope:
    key = f"adventure:{guild_id}:{adventure_id}:{scene_key}:scene"
    return usage.Scope(usage.identity("scene", key), guild_id, "system")


def _file(picture: GeneratedImage) -> discord.File:
    return discord.File(io.BytesIO(picture.data), filename=f"scene.{picture.extension}")


def _may_show_pictures(place: Any) -> bool:
    guild = getattr(place, "guild", None)
    if guild is None or guild.me is None:
        return False
    return bool(place.permissions_for(guild.me).attach_files)


async def _send_with(
    place: Any,
    picture: GeneratedImage,
    words: dict[str, Any],
    embed: discord.Embed,
    view: discord.ui.View | None,
) -> Any:
    """Post a scene with its picture; without it when Discord refuses the file."""
    try:
        with usage.observe("delivery", "image.adventure.cached"):
            return await place.send(
                **words, embed=embed, view=view, file=_file(picture)
            )
    except discord.NotFound:
        raise  # the place is gone, picture or not
    except discord.HTTPException as exc:
        logger.warning("adventure: a picture was refused: %s", exc)
        return await place.send(**words, embed=embed, view=view)


def _hand_to_router(view: discord.ui.View | None) -> None:
    """The router handles these presses, so discord.py need not remember them."""
    if view is not None:
        view.stop()


__all__ = ["Painter", "PlaceGoneError"]

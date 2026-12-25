"""The picture above a game's menu: the game's name on its own background.

Like the one above ``!help``: an attachment the embed does not name, so Discord shows
it above the text, and it stays there while the menu changes below it. It rides on
``view.help_nav_card``, which every place that shows a menu sends along
(:mod:`views.navigation`).
"""

from __future__ import annotations

import io
import logging
from typing import Any

import discord

logger = logging.getLogger("bot.views.games.menu_picture")

#: The game: its title, one line under it, and its background when the server chose no
#: style. The quiz has its own picture with the topic; a story shows its scenes.
MENUS: dict[str, tuple[str, str, str]] = {
    "games": ("Games", "What shall we play?", "dragon"),
    "world": ("The World", "Mine, fish, catch and farm", "blossom"),
    "adventure": ("Adventures", "A story with choices, dice and fights", "ruins"),
    "mining": ("Mining", "Dig, craft and go deeper", "cave"),
    "fishing": ("Fishing", "Cast your line and wait for a bite", "sea"),
    "creature": ("Creatures", "Catch them, collect them, battle", "forest"),
    "farm": ("Chicken Farm", "Hens lay eggs, also while you are away", "fields"),
    "blackjack": ("Blackjack", "Closest to 21 wins", "city"),
    "casino": ("Card games", "Blackjack, or poker at one table", "city"),
    "deathmatch": ("Deathmatch", "A duel, one against one", "forge"),
    "rps_tournament": ("Rock Paper Scissors", "One round or a tournament", "castle"),
    "counting": ("Counting", "Count together, one number each", "questions"),
    "chain": ("Word Chain", "Keep the word going, all together", "library"),
}


async def put_above(
    view: discord.ui.View | None,
    embed: discord.Embed,
    game: str,
    source: Any,
) -> None:
    """Give ``view`` the picture of ``game``; ``source`` is an interaction or context.

    Nothing happens for a menu with a picture of its own, for anything that is not a
    game, or when the server or the channel has no pictures.
    """
    words = MENUS.get(game)
    guild = getattr(source, "guild", None)
    if view is None or words is None or guild is None:
        return
    if getattr(view, "help_nav_card", None) is not None or embed.image.url:
        return
    from services import score_picture_service as pictures

    title, line, scene = words
    try:
        data = await pictures.menu_banner(
            guild,
            getattr(source, "channel", None),
            title,
            line,
            scene,
        )
    except Exception:  # noqa: BLE001 — a game opens without its picture
        logger.warning("menu picture left out for %s", game, exc_info=True)
        return
    if isinstance(data, bytes):
        view.help_nav_card = discord.File(  # type: ignore[attr-defined]
            io.BytesIO(data),
            filename=f"{game}.jpg",
        )


__all__ = ["MENUS", "put_above"]

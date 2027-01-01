"""What a press on an adventure's message does.

The ids look like ``adventure:pick:12:5:fish``. Everything that matters is in
the id and the database, so a press works the same before and after a restart.
"""

from __future__ import annotations

import logging
from typing import Any

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import adventure_service as service
from services.adventure.rules import SPECIAL, special_round
from services.adventure_service import ACTIVE, AdventureError, Game
from services.fights.moves import SPECIALS
from views.adventure.board import BOARD, board_press
from views.adventure.history import guidance, pages
from views.adventure.menu import is_staff, post_lobby
from views.adventure.painter import Painter
from views.adventure.render import sheet_embed
from views.adventure.saying import open_box
from views.base import BaseView
from views.games.fight_screen import SpecialPicker

logger = logging.getLogger("bot.views.adventure")


async def handle_press(
    painter: Painter,
    interaction: discord.Interaction,
    action: str,
) -> None:
    """``action`` is the id without its prefix."""
    name, *parts = action.split(":")
    press = _PRESSES.get(name)
    if name == BOARD:  # the lasting panel belongs to no one adventure
        await board_press(interaction, parts[0] if parts else "")
        return
    if name == "say":
        await open_box(painter, interaction, parts)
        return
    if press is None or not parts or not parts[0].isdigit():
        return
    # Discord gives three seconds; the database may need them.
    if not await safe_defer(interaction):
        return
    adventure_id = int(parts[0])
    try:
        game = await service.get(adventure_id)
        if game is None or game.guild_id != interaction.guild_id:
            raise AdventureError("I can't find this adventure any more.")
        await press(painter, interaction, game, parts[1:])
    except AdventureError as exc:
        await safe_followup(interaction, str(exc), ephemeral=True)
    if name == "journal":
        return  # Reading history must never repaint or advance the shared game.
    # Also after a refusal: the message may simply be behind.
    await painter.paint(adventure_id)


async def _hero(
    _painter: Painter,
    interaction: discord.Interaction,
    game: Game,
    parts: list[str],
) -> None:
    await service.join(game.id, interaction.user.id, parts[0] if parts else "")


async def _begin(
    _painter: Painter,
    interaction: discord.Interaction,
    game: Game,
    _parts: list[str],
) -> None:
    await service.begin(game.id, interaction.user.id)


async def _pick(
    painter: Painter,
    interaction: discord.Interaction,
    game: Game,
    parts: list[str],
) -> None:
    if len(parts) != 2 or not parts[0].isdigit():
        return
    turn, choice = int(parts[0]), parts[1]
    if choice == SPECIAL and await _offer_specials(painter, interaction, game, turn):
        return
    await service.choose(game.id, turn, interaction.user.id, choice)


async def _offer_specials(
    painter: Painter,
    interaction: discord.Interaction,
    game: Game,
    turn: int,
) -> bool:
    """Who learned moves chooses one, only for them; ``False`` when there is no choice."""
    state = game.state
    hero = state.hero(interaction.user.id) if state else None
    if state is None or hero is None or game.status != ACTIVE or turn != state.turn:
        return False  # the service says what is wrong
    if (
        not hero.moves
        or state.foe is None
        or special_round(hero, state.foe) != state.foe.round
    ):
        return False
    own = hero.hero_class.special

    async def picked(press: discord.Interaction, move: str) -> None:
        if not await safe_defer(press):
            return
        try:
            await service.choose(game.id, turn, press.user.id, move)
            name = SPECIALS[own if move == SPECIAL else move].label
            text = f"✅ You chose **{name}**."
        except AdventureError as exc:
            text = str(exc)
        picker.stop()
        await safe_edit(press, content=text, view=discord.ui.View())
        await painter.paint(game.id)

    picker = SpecialPicker(interaction.user, own, hero.moves, picked)
    picker.message = await safe_followup(
        interaction,
        SpecialPicker.text(own, hero.moves),
        view=picker,
        ephemeral=True,
    )
    return True


async def _resume(
    _painter: Painter,
    interaction: discord.Interaction,
    game: Game,
    _parts: list[str],
) -> None:
    await service.resume(game.id, interaction.user.id)


async def _again(
    _painter: Painter,
    interaction: discord.Interaction,
    game: Game,
    _parts: list[str],
) -> None:
    """The same story, level and pace, as a new invitation in the channel."""
    channel: Any = interaction.channel
    if isinstance(channel, discord.Thread) and channel.id == game.thread_id:
        channel = channel.parent
    if game.player(interaction.user.id) is None:
        raise AdventureError("Start your own with `!adventure`.")
    message = await post_lobby(
        interaction.guild,
        channel,
        interaction.user,
        story=game.story_key,
        level=game.level_key,
        pace=game.pace_key,
    )
    await safe_followup(
        interaction,
        f"A new invitation: {message.jump_url}",
        ephemeral=True,
    )


async def _more(
    painter: Painter,
    interaction: discord.Interaction,
    game: Game,
    _parts: list[str],
) -> None:
    view = MoreView(painter, interaction.user, game)
    view.message = await safe_followup(
        interaction,
        embed=sheet_embed(game, interaction.user.id),
        view=view,
        ephemeral=True,
    )


class JournalView(BaseView):
    """A private snapshot. Open the party's Journal again for later turns."""

    def __init__(self, user: discord.Member | discord.User, entries: list[str]) -> None:
        super().__init__(user, timeout=300)
        self.entries = entries
        self.index = len(entries) - 1

    def page(self) -> discord.Embed:
        self.older.disabled = self.index == 0
        self.newer.disabled = self.index == len(self.entries) - 1
        embed = discord.Embed(
            title="Adventure journal", description=self.entries[self.index]
        )
        embed.set_footer(
            text=f"{self.index + 1} of {len(self.entries)} · Reopen Journal to refresh"
        )
        return embed

    @discord.ui.button(label="Earlier", style=discord.ButtonStyle.secondary)
    async def older(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        self.index = max(0, self.index - 1)
        await safe_edit(interaction, embed=self.page(), view=self)

    @discord.ui.button(label="Later", style=discord.ButtonStyle.secondary)
    async def newer(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        self.index = min(len(self.entries) - 1, self.index + 1)
        await safe_edit(interaction, embed=self.page(), view=self)


async def _journal(
    _painter: Painter,
    interaction: discord.Interaction,
    game: Game,
    _parts: list[str],
) -> None:
    if (
        game.player(interaction.user.id) is None
        or interaction.channel_id != (game.thread_id or game.channel_id)
        or game.status not in (ACTIVE, service.PAUSED, service.FINISHED)
        or not game.can_go_on
    ):
        raise AdventureError(
            "Only party members can read the journal on a compatible game page."
        )
    entries = pages(game, await service.journal(game.id))
    if hint := guidance(game, interaction.user.id):
        entries[-1] += f"\n\n{hint}"
    view = JournalView(interaction.user, entries)
    view.message = await safe_followup(
        interaction, embed=view.page(), view=view, ephemeral=True
    )


_PRESSES = {
    "journal": _journal,
    "hero": _hero,
    "begin": _begin,
    "pick": _pick,
    "resume": _resume,
    "again": _again,
    "more": _more,
}


class MoreView(BaseView):
    """Under a member's private page: leave, or end it for everybody."""

    def __init__(
        self,
        painter: Painter,
        user: discord.Member | discord.User,
        game: Game,
    ) -> None:
        super().__init__(user)
        self.painter = painter
        self.game_id = game.id
        if not game.is_open or game.player(user.id) is None:
            self.remove_item(self.leave)
        if not game.is_open or not (user.id == game.host_id or is_staff(user)):
            self.remove_item(self.end)

    async def _done(self, interaction: discord.Interaction, text: str) -> None:
        self.stop()
        await safe_edit(
            interaction,
            embed=discord.Embed(description=text),
            view=discord.ui.View(),
        )
        await self.painter.paint(self.game_id)

    @discord.ui.button(label="Leave", emoji="🚪", style=discord.ButtonStyle.secondary)
    async def leave(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if not await safe_defer(interaction):
            return
        try:
            await service.leave(self.game_id, interaction.user.id)
        except AdventureError as exc:
            await self._done(interaction, str(exc))
            return
        await self._done(interaction, "You left this adventure.")

    @discord.ui.button(
        label="End it for everybody",
        emoji="🛑",
        style=discord.ButtonStyle.danger,
    )
    async def end(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if not await safe_defer(interaction):
            return
        try:
            await service.stop(
                self.game_id,
                interaction.user.id,
                is_staff=is_staff(interaction.user),
            )
        except AdventureError as exc:
            await self._done(interaction, str(exc))
            return
        await self._done(interaction, "You ended this adventure for everybody.")


__all__ = ["MoreView", "handle_press"]

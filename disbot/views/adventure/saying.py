"""Typing what you do: a text box, then a private page to confirm the choice.

The buttons are always there too. When the AI does not know what is meant, this
says so and nothing has happened.
"""

from __future__ import annotations

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import adventure_service as service
from services.adventure import listener, rules
from services.adventure.rules import RuleError
from services.adventure_service import ACTIVE, AdventureError, Game
from views.adventure.painter import Painter
from views.base import BaseView


def alternatives(game: Game, user_id: int) -> str:
    """Offer real actions without attributing a technical failure to the player."""
    story, state = game.story, game.state
    hero = state.hero(user_id) if state else None
    text = (
        "Nothing happened. I couldn't confirm one action. Try one move or use a button."
    )
    if story is None or state is None or hero is None:
        return text
    labels = [
        choice.label
        for choice in listener.choices(story, state, hero)
        if not state.foe
        or not hero.rest
        or choice.key in (rules.ATTACK, rules.DEFEND, rules.TRICK)
    ]
    return text + ("\nOptions: " + " · ".join(labels[:4]) if labels else "")


async def open_box(
    painter: Painter,
    interaction: discord.Interaction,
    parts: list[str],
) -> None:
    """Show the text box. It has to be the first answer to the press."""
    if len(parts) != 2 or not all(part.isdigit() for part in parts):
        return
    await interaction.response.send_modal(SayBox(painter, int(parts[0]), int(parts[1])))


class SayBox(discord.ui.Modal, title="What do you do?"):
    typed: discord.ui.TextInput = discord.ui.TextInput(
        label="In your own words",
        placeholder="An AI looks which of your choices this is. The dice stay the dice.",
        max_length=listener.MAX_TYPED,
    )

    def __init__(self, painter: Painter, adventure_id: int, turn: int) -> None:
        super().__init__(timeout=600)
        self.painter = painter
        self.adventure_id = adventure_id
        self.turn = turn

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
        try:
            game = await _playable(self.adventure_id, self.turn, interaction)
            choice = await listener.understand(
                game,
                interaction.user.id,
                str(self.typed.value),
            )
        except (AdventureError, RuleError) as exc:
            await safe_followup(interaction, str(exc), ephemeral=True)
            return
        if choice is None:
            await safe_followup(
                interaction, alternatives(game, interaction.user.id), ephemeral=True
            )
            return
        view = ConfirmView(interaction.user, self.painter, game.id, self.turn, choice)
        view.message = await safe_followup(
            interaction,
            f"You mean: {choice.emoji} **{choice.label}**?"
            + (f"\n{choice.about}" if choice.about else "")
            + "\nOnly this action will be submitted. The outcome is still up to the game.",
            view=view,
            ephemeral=True,
        )


async def _playable(
    adventure_id: int,
    turn: int,
    interaction: discord.Interaction,
) -> Game:
    """The game, when this member can choose in this turn (raises AdventureError)."""
    game = await service.get(adventure_id)
    if game is None or game.guild_id != interaction.guild_id:
        raise AdventureError("I can't find this adventure any more.")
    if game.player(interaction.user.id) is None:
        raise AdventureError(
            "You are not in this adventure. Start your own with `!adventure`.",
        )
    if game.status != ACTIVE or game.state is None or not game.can_go_on:
        raise AdventureError("This adventure is not going on now.")
    if game.state.turn != turn:
        raise AdventureError("That turn is over. Look at the newest message.")
    return game


class ConfirmView(BaseView):
    """Only for who typed it: yes, or back to the buttons."""

    STANDARD_NAV = False

    def __init__(
        self,
        player: discord.Member | discord.User,
        painter: Painter,
        adventure_id: int,
        turn: int,
        choice: listener.Choice,
    ) -> None:
        super().__init__(player, timeout=600)
        self.painter = painter
        self.adventure_id = adventure_id
        self.turn = turn
        self.choice = choice

    @discord.ui.button(
        label="Yes, do it", emoji="✅", style=discord.ButtonStyle.success
    )
    async def yes(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if not await safe_defer(interaction):
            return
        self.stop()
        try:
            await service.choose(
                self.adventure_id,
                self.turn,
                interaction.user.id,
                self.choice.key,
            )
            text = f"✅ You chose **{self.choice.label}**."
        except AdventureError as exc:
            text = str(exc)
        await safe_edit(interaction, content=text, view=discord.ui.View())
        await self.painter.paint(self.adventure_id)

    @discord.ui.button(label="No", emoji="✖️", style=discord.ButtonStyle.secondary)
    async def no(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        self.stop()
        if await safe_defer(interaction):
            await safe_edit(
                interaction,
                content="Nothing happened. Type it again, or press a button.",
                view=discord.ui.View(),
            )


__all__ = ["ConfirmView", "SayBox", "open_box"]

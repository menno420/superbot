"""What every duel screen shares: the four buttons, the bars and the rules."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import discord

from services.fights.duel import Duel, Duelist, move_label
from services.fights.engine import SPECIAL_REST
from services.fights.moves import ATTACK, LABELS, MOVES, SPECIAL, SPECIALS
from utils.characters import CHARACTERS, character_of

_BAR = 10

Pressed = Callable[[discord.Interaction, str], Awaitable[None]]


class MoveButton(discord.ui.Button):
    """One of the four moves; what a press does belongs to the screen."""

    def __init__(self, move: str, pressed: Pressed) -> None:
        label = LABELS[move]
        super().__init__(
            label=label.label,
            emoji=label.emoji,
            style=(
                discord.ButtonStyle.danger
                if move == ATTACK
                else discord.ButtonStyle.primary
            ),
            row=0,
        )
        self.move = move
        self._pressed = pressed

    async def callback(self, interaction: discord.Interaction) -> None:
        await self._pressed(interaction, self.move)


def add_moves(view: discord.ui.View, pressed: Pressed) -> None:
    for move in MOVES:
        view.add_item(MoveButton(move, pressed))


def paint_moves(view: discord.ui.View, duel: Duel, key: int) -> None:
    """For one player: the special move has its own name, and rests visibly."""
    rest = duel.fighter(key).rest
    for item in view.children:
        if isinstance(item, MoveButton) and item.move == SPECIAL:
            emoji, label = move_label(duel, key, SPECIAL)
            item.emoji = discord.PartialEmoji.from_str(emoji)
            item.label = f"{label} (in {rest})" if rest else label
            item.disabled = bool(rest)


def bar(now: int, most: int) -> str:
    full = -(-_BAR * max(now, 0) // most)  # rounded up: alive is never an empty bar
    return f"{'🟩' * full}{'⬛' * (_BAR - full)} {max(now, 0)}/{most}"


def side(duel: Duel, who: Duelist, *, chose: bool = False) -> str:
    """One fighter: name, health, and the special move everybody may know about."""
    fighter = duel.fighter(who.key)
    line = f"**{who.name}**"
    if fighter.special:
        character = character_of(who.character)
        special = SPECIALS[fighter.special]
        ready = f"in {fighter.rest}" if fighter.rest else "ready"
        line = (
            f"{character.emoji} {line}{' ✅' if chose else ''}\n"
            f"{bar(fighter.health, fighter.most)}\n"
            f"-# {special.emoji} {special.label} {ready}"
        )
    else:
        line = f"{line}\n{bar(fighter.health, fighter.most)}"
    return line


def rules_text() -> str:
    """The moves, once, for every page that explains a duel."""
    return "\n".join(
        f"{move.emoji} **{move.label}**: {move.description}."
        for move in LABELS.values()
    )


def specials_text() -> str:
    from services.adventure.heroes import HEROES

    lines = []
    for character in CHARACTERS.values():
        special = SPECIALS[HEROES[character.key].special]
        lines.append(
            f"{character.emoji} **{special.label}**: {special.description}.",
        )
    lines.append(f"-# After you use it, it rests for {SPECIAL_REST} rounds.")
    return "\n".join(lines)


__all__ = [
    "MoveButton",
    "add_moves",
    "bar",
    "paint_moves",
    "rules_text",
    "side",
    "specials_text",
]

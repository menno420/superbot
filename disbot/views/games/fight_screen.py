"""What every fight screen shares: the move buttons, the bars and the rules."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence

import discord

from services.fights.duel import Duel, Duelist, move_label
from services.fights.engine import SPECIAL_REST
from services.fights.moves import (
    ATTACK,
    BOW,
    LABELS,
    MOVES,
    ROBE_DESCRIPTION,
    SPECIAL,
    SPECIALS,
    STAFF,
    SWORD,
    statuses,
)
from utils.characters import CHARACTERS, character_of
from views.base import BaseView

_BAR = 10

Pressed = Callable[[discord.Interaction, str], Awaitable[None]]


class MoveButton(discord.ui.Button):
    """One of the moves; what a press does belongs to the screen."""

    def __init__(self, move: str, pressed: Pressed, row: int = 0) -> None:
        label = LABELS.get(move) or SPECIALS[move]
        super().__init__(
            label=label.label,
            emoji=label.emoji,
            style=(
                discord.ButtonStyle.danger
                if move == ATTACK
                else discord.ButtonStyle.primary
            ),
            row=row,
        )
        self.move = move
        self._pressed = pressed

    async def callback(self, interaction: discord.Interaction) -> None:
        await self._pressed(interaction, self.move)


def add_moves(
    view: discord.ui.View,
    pressed: Pressed,
    learned: tuple[str, ...] = (),
) -> None:
    """The four moves, and a second row with what one player learned."""
    for move in MOVES:
        view.add_item(MoveButton(move, pressed))
    for move in learned:
        view.add_item(MoveButton(move, pressed, row=1))


class SpecialPicker(BaseView):
    """Only for one player: which special move they make now.

    The buttons under a fight are for everybody in it, so who learned moves
    chooses here.
    """

    STANDARD_NAV = False

    def __init__(
        self,
        player: discord.Member | discord.User,
        own: str,
        learned: Sequence[str],
        pressed: Pressed,
    ) -> None:
        super().__init__(player, timeout=600)
        for number, move in enumerate((own, *learned)):
            button = MoveButton(move, pressed)
            button.style = (
                discord.ButtonStyle.secondary if number else discord.ButtonStyle.primary
            )
            if not number:
                button.move = SPECIAL
            self.add_item(button)

    @staticmethod
    def text(own: str, learned: Sequence[str]) -> str:
        return "**Which special move?**\n" + "\n".join(
            f"{SPECIALS[m].emoji} **{SPECIALS[m].label}**: {SPECIALS[m].description}."
            for m in (own, *learned)
        )


def paint_moves(view: discord.ui.View, duel: Duel, key: int) -> None:
    """For one player: the special move has its own name, and rests visibly."""
    rest = duel.fighter(key).rest
    for item in view.children:
        if isinstance(item, MoveButton) and item.row == 1:
            item.disabled = bool(rest)
        elif isinstance(item, MoveButton) and item.move == SPECIAL:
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
        if fighter.learned:
            more = len(fighter.learned)
            line += f" · {more} learned {'move' if more == 1 else 'moves'}"
    else:
        line = f"{line}\n{bar(fighter.health, fighter.most)}"
    style = [f"{fighter.weapon.emoji} {fighter.weapon.label}"]
    if fighter.weapon is SWORD:
        style = []
    if who.wears_robe:
        style.append("🧙 Robe")
    if style:
        line += f"\n-# {' · '.join(style)}"
    if fighter.status:
        line += f"\n-# {statuses(fighter.status)}"
    return line


def rules_text() -> str:
    """The moves, once, for every page that explains a duel."""
    return "\n".join(
        f"{move.emoji} **{move.label}**: {move.description}."
        for move in LABELS.values()
    )


def styles_text() -> str:
    """What a staff, a bow and a robe change, for the pages that explain a duel."""
    lines = [
        f"{weapon.emoji} **{weapon.label}**: {weapon.description}."
        for weapon in (STAFF, BOW)
    ]
    lines.append(f"🧙 **Robe**: {ROBE_DESCRIPTION}.")
    lines.append("-# With a sword and a chestplate, the moves work as written above.")
    return "\n".join(lines)


def specials_text() -> str:
    from services.adventure.heroes import HEROES

    lines = []
    for character in CHARACTERS.values():
        special = SPECIALS[HEROES[character.key].special]
        lines.append(
            f"{character.emoji} **{special.label}**: {special.description}.",
        )
    lines.append(
        f"-# After you use it, it rests for {SPECIAL_REST} rounds. Learn more special "
        "moves with `!skills`; they all rest together.",
    )
    return "\n".join(lines)


__all__ = [
    "MoveButton",
    "SpecialPicker",
    "add_moves",
    "bar",
    "paint_moves",
    "rules_text",
    "side",
    "specials_text",
    "styles_text",
]

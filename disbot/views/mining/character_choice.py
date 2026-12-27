"""Choosing who you are: first everybody, then one of them as your own card.

The look at one character is the member's real card as that character, so it shows
what the choice changes. Nothing is chosen or paid before the green button.

The start for new members uses the same two screens with ``starting``: staying who
you are is a choice there, and choosing opens the server (``adventurer_start``).
"""

from __future__ import annotations

import io

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit
from services import adventurer_start, character_service
from services.adventure.heroes import HEROES, SPECIALS
from utils.character_card import render_lineup
from utils.characters import CHARACTERS, STATS, Character
from utils.ui_constants import ERROR_COLOR, MINING_COLOR, SUCCESS_COLOR
from views.base import HubView

_LINEUP = "characters.png"
_CARD = "character.png"
_START_TIMEOUT = 14 * 60  # a private message can be edited for fifteen minutes


def _file(png: bytes | None, name: str, embed: discord.Embed) -> discord.File | None:
    if png is None:
        return None
    embed.set_image(url=f"attachment://{name}")
    return discord.File(io.BytesIO(png), filename=name)


def _learning(character: Character) -> str:
    if character.others:
        return (
            f"📚 {round(100 * character.others)}% extra XP with everything you do, "
            "spread over your other stats"
        )
    faster = [k for k, speed in character.learns.items() if speed > 1]
    slower = [k for k, speed in character.learns.items() if speed < 1]
    names = " and ".join(STATS[k].label for k in faster)
    return f"📚 Learns {names} faster, {STATS[slower[0]].label} slower"


def about(character: Character) -> str:
    lines = [character.about, ""]
    if character.ahead:
        ahead = " and ".join(
            f"{STATS[key].emoji} {STATS[key].label} +{level}"
            for key, level in character.ahead.items()
        )
        lines.append(f"🏁 Starts with {ahead}")
    lines.append(_learning(character))
    special = SPECIALS[HEROES[character.key].special]
    lines.append(
        f"{special.emoji} In adventures: **{special.label}**, {special.description}",
    )
    return "\n".join(lines)


async def build_choice(
    author: discord.Member | discord.User,
    guild_id: int,
    *,
    starting: bool = False,
) -> tuple[discord.Embed, CharacterChoiceView, discord.File | None]:
    sheet = await character_service.sheet(guild_id, author.id)
    lines = [
        f"You are the {sheet.character.emoji} **{sheet.character.label}**.",
        "Press a character to see yourself as that one.",
        *(
            ["Want to stay who you are? Press your own character, then **Stay**."]
            if starting
            else []
        ),
        "",
        "Everybody can master every stat; a character decides where you start and "
        "what you learn fastest.",
        "",
    ]
    lines += [
        f"{s.emoji} **{s.label}** · {s.helps}\n-# Train it with {s.trained_by}"
        for s in STATS.values()
    ]
    if sheet.cost:
        lines += [
            "",
            f"Changing costs {sheet.cost} 🪙. What you trained stays yours. Skills "
            "you paid for with this character's head start give their points back.",
        ]
    embed = discord.Embed(
        title="🧭 Who are you?",
        description="\n".join(lines),
        color=MINING_COLOR,
    )
    view = CharacterChoiceView(
        author,
        guild_id,
        sheet.character.key,
        starting=starting,
    )
    return embed, view, _file(render_lineup(), _LINEUP, embed)


async def open_choice(
    interaction: discord.Interaction,
    author: discord.Member | discord.User,
    guild_id: int,
    *,
    starting: bool = False,
) -> bool:
    """Show everybody in this message; ``False`` when Discord refused."""
    if not await safe_defer(interaction):
        return False
    embed, view, picture = await build_choice(author, guild_id, starting=starting)
    await _show(interaction, embed, view, picture)
    return True


async def _show(
    interaction: discord.Interaction,
    embed: discord.Embed,
    view: discord.ui.View,
    picture: discord.File | None,
) -> None:
    await safe_edit(
        interaction,
        embed=embed,
        view=view,
        attachments=[picture] if picture is not None else [],
    )


class _Look(discord.ui.Button):
    def __init__(self, character: Character, *, is_you: bool) -> None:
        super().__init__(
            label=character.label,
            emoji=character.emoji,
            style=(
                discord.ButtonStyle.primary if is_you else discord.ButtonStyle.secondary
            ),
            row=0,
        )
        self.character = character

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction):
            return
        view: CharacterChoiceView | CharacterLookView = self.view  # type: ignore[assignment]
        await _look(
            interaction,
            view._author,
            view.guild_id,
            self.character,
            starting=view.starting,
        )
        view.stop()


async def _look(
    interaction: discord.Interaction,
    author: discord.Member | discord.User,
    guild_id: int,
    character: Character,
    *,
    note: str = "",
    ok: bool | None = None,
    starting: bool = False,
) -> None:
    from views.mining.character_panel import build_character_doll

    sheet = await character_service.sheet(guild_id, author.id)
    color = MINING_COLOR if ok is None else SUCCESS_COLOR if ok else ERROR_COLOR
    embed = discord.Embed(
        title=f"{character.emoji} {character.label}",
        description=(f"{note}\n\n" if note else "") + about(character),
        color=color,
    )
    png = await build_character_doll(author.id, guild_id, as_character=character.key)
    await _show(
        interaction,
        embed,
        CharacterLookView(author, guild_id, sheet, character, starting=starting),
        _file(png, _CARD, embed),
    )


class CharacterChoiceView(HubView):
    """Everybody you can be."""

    SUBSYSTEM = "mining"

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int,
        current: str,
        *,
        starting: bool = False,
    ) -> None:
        self.STANDARD_NAV = not starting  # a newcomer has no menus to go back to
        super().__init__(author)
        self.guild_id = guild_id
        self.starting = starting
        if starting:
            self.timeout = _START_TIMEOUT
            self.remove_item(self.back_btn)
        for character in CHARACTERS.values():
            self.add_item(_Look(character, is_you=character.key == current))

    @discord.ui.button(
        label="↩ My character",
        style=discord.ButtonStyle.secondary,
        row=1,
    )
    async def back_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        await _to_card(interaction, self)


class CharacterLookView(HubView):
    """One character: become it, or look at another."""

    SUBSYSTEM = "mining"

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int,
        sheet: character_service.Sheet,
        character: Character,
        *,
        starting: bool = False,
    ) -> None:
        self.STANDARD_NAV = not starting
        super().__init__(author)
        self.guild_id = guild_id
        self.starting = starting
        self.character = character
        self.seen = sheet.changes
        is_you = character.key == sheet.character.key
        price = f"{sheet.cost} 🪙" if sheet.cost else "free"
        self.become_btn.label = (
            f"You are the {character.label}"
            if is_you
            else f"Become the {character.label} ({price})"
        )
        self.become_btn.disabled = is_you
        if starting:
            self.timeout = _START_TIMEOUT
            self.become_btn.disabled = False
            self.back_btn.label = "↩ All characters"
            if is_you:
                self.become_btn.label = f"Stay the {character.label}"
        for other in CHARACTERS.values():
            if other.key != character.key:
                self.add_item(_Look(other, is_you=other.key == sheet.character.key))

    @discord.ui.button(style=discord.ButtonStyle.success, row=1)
    async def become_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not await safe_defer(interaction) or self.is_finished():
            return
        self.stop()  # no wait since the look: two presses, one choice
        if self.starting:
            await self._begin(interaction)
            return
        result = await character_service.choose(
            self.guild_id,
            self._author.id,
            self.character.key,
            seen=self.seen,
        )
        await _look(
            interaction,
            self._author,
            self.guild_id,
            self.character,
            note=("✅ " if result.ok else "❌ ") + result.message,
            ok=result.ok,
        )

    async def _begin(self, interaction: discord.Interaction) -> None:
        """Choose at the start; what comes back is the last screen, without buttons."""
        if not isinstance(interaction.user, discord.Member):
            return
        result = await adventurer_start.begin(
            interaction.user,
            self.character.key,
            seen=self.seen,
        )
        if not result.ok:
            await _look(
                interaction,
                self._author,
                self.guild_id,
                self.character,
                note=f"❌ {result.message}",
                ok=False,
                starting=True,
            )
            return
        embed = discord.Embed(description=result.message, color=SUCCESS_COLOR)
        await _show(interaction, embed, discord.ui.View(), None)

    @discord.ui.button(
        label="↩ My character",
        style=discord.ButtonStyle.secondary,
        row=1,
    )
    async def back_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if self.starting:
            if await open_choice(
                interaction,
                self._author,
                self.guild_id,
                starting=True,
            ):
                self.stop()
            return
        await _to_card(interaction, self)


async def _to_card(
    interaction: discord.Interaction,
    view: CharacterChoiceView | CharacterLookView,
) -> None:
    if not await safe_defer(interaction):
        return
    from views.mining.character_hub import MiningCharacterHubView
    from views.mining.character_panel import build_character_card

    author = view._author
    embed, card = await build_character_card(
        author.id,
        view.guild_id,
        name=author.display_name,
    )
    await _show(
        interaction,
        embed,
        MiningCharacterHubView(author, view.guild_id),
        card,
    )
    view.stop()


__all__ = [
    "CharacterChoiceView",
    "CharacterLookView",
    "about",
    "build_choice",
    "open_choice",
]

"""Choose how rankings and quizzes look in a server, with an example first.

Opened with **Style** under a leaderboard or on the quiz admin page. It is a
private page: choosing shows an example, and only **Use this style** saves.
"""

from __future__ import annotations

import io

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import ai_gateway
from services import score_picture_service as pictures
from services import server_background_service as own
from services.settings_mutation import (
    SettingsMutationError,
    SettingsMutationPipeline,
    UnauthorizedSettingsMutationError,
)
from utils.scenes import OWN, SCENES, Scene
from utils.score_pictures import PictureRow, render_ranking
from utils.ui_constants import UTILITY_COLOR
from utils.ux_patterns.image_builders import render_leaderboard_image
from views.base import BaseView

_FILENAME = "style.jpg"
_EXAMPLE = (("First", 48), ("Second", 41), ("Third", 37), ("Fourth", 29))

_WORDS = {
    pictures.AUTO: ("Automatic", "🎨", "Every board and quiz topic has its own"),
    pictures.BARS: ("Plain bars", "📊", "Bars instead of a podium"),
    pictures.NONE: ("No pictures", "🚫", "Only text"),
}


def style_label(style: str) -> str:
    if style in SCENES:
        return f"{SCENES[style].emoji} {SCENES[style].label}"
    if style not in _WORDS:
        return f"🖼️ {OWN[style].label if style in OWN else 'Our background'}"
    label, emoji, _ = _WORDS[style]
    return f"{emoji} {label}"


_VALUES = tuple(f"{score} right" for _, score in _EXAMPLE)


def _example(style: str) -> bytes | None:
    if style == pictures.BARS:
        return render_leaderboard_image(
            tuple((name, float(score)) for name, score in _EXAMPLE),
            title="Example",
            value_texts=_VALUES,
        )
    scene = pictures.scene_for(style, "aurora")
    return example_on(scene) if scene is not None else None


def example_on(scene: str | Scene) -> bytes | None:
    """A small ranking on this background."""
    return render_ranking(
        "Example",
        [
            PictureRow(place, name, value, own=place == 4)
            for place, ((name, _), value) in enumerate(
                zip(_EXAMPLE, _VALUES, strict=True),
                start=1,
            )
        ],
        scene,
    )


async def _screen(
    chosen: str,
    current: str,
) -> tuple[discord.Embed, discord.File | None]:
    lines = [
        "This is the background of rankings, quizzes and member cards in this server.",
        "",
        f"In use now: **{style_label(current)}**",
    ]
    if chosen != current:
        lines.append(f"Example: **{style_label(chosen)}**. Not saved yet.")
    if chosen == pictures.AUTO:
        lines += [
            "",
            "Every board and quiz topic has its own background, such as the sea "
            "for fishing and northern lights for the Norse quiz.",
        ]
    embed = discord.Embed(
        title="🎨 Style",
        description="\n".join(lines),
        color=UTILITY_COLOR,
    )
    picture = await pictures.draw(lambda: _example(chosen))
    if picture is None:
        return embed, None
    embed.set_image(url=f"attachment://{_FILENAME}")
    return embed, discord.File(io.BytesIO(picture), filename=_FILENAME)


async def open_style(interaction: discord.Interaction) -> None:
    """Send the private page to somebody who may change it."""
    if interaction.guild is None or not await safe_defer(interaction):
        return
    if not await pictures.may_choose(interaction.user, interaction.guild):
        await safe_followup(
            interaction,
            "Only server admins can change the style.",
            ephemeral=True,
        )
        return
    current = await pictures.load_style(interaction.guild.id)
    embed, file = await _screen(current, current)
    view = ScoreStyleView(
        interaction.user,
        current,
        current,
        await own.of_server(interaction.guild.id),
        ai=ai_gateway.image_guild_admitted(interaction.guild.id),
    )
    view.message = await safe_followup(
        interaction,
        embed=embed,
        view=view,
        file=file,
        ephemeral=True,
    )


class ScoreStyleView(BaseView):
    """The menu with styles, and the button that saves."""

    SUBSYSTEM = pictures.SUBSYSTEM
    STANDARD_NAV = False  # a private extra page; the board stays open above it

    def __init__(
        self,
        author: discord.Member | discord.User,
        chosen: str,
        current: str,
        ours: list[tuple[str, str]] | None = None,
        *,
        ai: bool = False,
    ) -> None:
        super().__init__(author)
        self.chosen = chosen
        self.current = current
        self.ours = ours or []
        self.ai = ai
        self.add_item(_StyleSelect(chosen, self.ours))
        self.save.disabled = chosen == current
        if not ai:
            self.remove_item(self.have_made)
        if not own.is_key(chosen):
            self.remove_item(self.remove)

    async def show(
        self,
        interaction: discord.Interaction,
        chosen: str,
        current: str,
    ) -> None:
        guild = interaction.guild
        if guild is None or (
            own.is_key(chosen) and not await own.load(guild.id, chosen)
        ):
            chosen = pictures.AUTO  # removed in the meantime
        embed, file = await _screen(chosen, current)
        ours = await own.of_server(guild.id) if guild is not None else []
        view = ScoreStyleView(interaction.user, chosen, current, ours, ai=self.ai)
        view.message = interaction.message
        await safe_edit(
            interaction,
            embed=embed,
            view=view,
            attachments=[file] if file else [],
        )

    @discord.ui.button(
        label="Use this style",
        emoji="✅",
        style=discord.ButtonStyle.success,
        row=1,
    )
    async def save(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if not await safe_defer(interaction):
            return
        try:
            await SettingsMutationPipeline().set_value(
                interaction.guild,
                pictures.SUBSYSTEM,
                pictures.SETTING,
                self.chosen,
                interaction.user,
            )
        except UnauthorizedSettingsMutationError:
            text = "Only server admins can change the style."
        except SettingsMutationError:
            text = "That could not be saved. Please try again."
        else:
            await self.show(interaction, self.chosen, self.chosen)
            return
        await safe_followup(interaction, text, ephemeral=True)

    @discord.ui.button(
        label="Have one made",
        emoji="✨",
        style=discord.ButtonStyle.primary,
        row=1,
    )
    async def have_made(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        from views.own_background import DescribeModal

        await interaction.response.send_modal(DescribeModal())

    @discord.ui.button(
        label="Remove",
        emoji="🗑️",
        style=discord.ButtonStyle.danger,
        row=1,
    )
    async def remove(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        guild = interaction.guild
        if guild is None or not await safe_defer(interaction):
            return
        if not await pictures.may_choose(interaction.user, guild):
            await safe_followup(
                interaction,
                "Only server admins can change the style.",
                ephemeral=True,
            )
            return
        current = self.current
        if current == self.chosen:
            try:
                await SettingsMutationPipeline().set_value(
                    guild,
                    pictures.SUBSYSTEM,
                    pictures.SETTING,
                    pictures.AUTO,
                    interaction.user,
                )
            except SettingsMutationError:
                await safe_followup(
                    interaction,
                    "That could not be saved. Please try again.",
                    ephemeral=True,
                )
                return
            current = pictures.AUTO
        await own.remove(guild.id, self.chosen)
        await self.show(interaction, current, current)


class _StyleSelect(discord.ui.Select):
    def __init__(self, chosen: str, ours: list[tuple[str, str]]) -> None:
        options = []
        for style in pictures.STYLES:
            emoji, label = style_label(style).split(" ", 1)
            options.append(
                discord.SelectOption(
                    label=label,
                    value=style,
                    emoji=emoji,
                    description=_WORDS[style][2] if style in _WORDS else None,
                    default=style == chosen,
                ),
            )
        options += [
            discord.SelectOption(
                label=name,
                value=key,
                emoji="🖼️",
                description="Made for this server",
                default=key == chosen,
            )
            for key, name in ours
        ]
        super().__init__(placeholder="Choose a style", options=options, row=0)

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if await safe_defer(interaction) and isinstance(view, ScoreStyleView):
            await view.show(interaction, self.values[0], view.current)


class StyleButton(discord.ui.Button):
    """Opens the page; put it only where the member may change the style."""

    def __init__(self, row: int) -> None:
        super().__init__(
            label="Style",
            emoji="🎨",
            style=discord.ButtonStyle.secondary,
            row=row,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        await open_style(interaction)


__all__ = ["ScoreStyleView", "StyleButton", "example_on", "open_style", "style_label"]

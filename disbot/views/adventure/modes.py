"""``!adventuremode`` / ``/adventuremode``: how rough stories and pictures may get."""

from __future__ import annotations

import logging

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services.adventure import library, modes
from services.adventure.config import SUBSYSTEM
from services.adventure.story import Story
from services.ai_gateway import PictureLevel, StoryMode
from services.settings_mutation import (
    SettingsMutationError,
    SettingsMutationPipeline,
    UnauthorizedSettingsMutationError,
)
from views.adventure.render import ADVENTURE_COLOR
from views.base import BaseView

logger = logging.getLogger("bot.views.adventure.modes")


def modes_embed(
    story: StoryMode, picture: PictureLevel, *, asks: bool = False
) -> discord.Embed:
    def lines(about: dict, chosen: object) -> str:
        return "\n".join(
            f"{it.emoji} **{it.label}**{' ✅' if key is chosen else ''}: {it.line}"
            for key, it in about.items()
        )

    embed = discord.Embed(
        title="🎚️ Adventure mode",
        description=(
            "How rough adventures may get in this server. Changes count from the next "
            "turn, also in games that are going on."
        ),
        color=ADVENTURE_COLOR,
    )
    embed.add_field(
        name="Stories by the AI", value=lines(modes.STORY_MODES, story), inline=False
    )
    embed.add_field(
        name="Pictures, also with /imagine",
        value=lines(modes.PICTURE_LEVELS, picture),
        inline=False,
    )
    embed.add_field(
        name="Good to know",
        value=(
            f"{modes.NEVER}\n"
            "The AI can still turn down an idea by itself. A story that is rougher "
            "than the mode is hidden until you choose that mode again."
        ),
        inline=False,
    )
    if asks:
        embed.add_field(
            name="🔥 Turn on Open?",
            value=(
                "Everybody who can play here may then read brutal and shocking "
                "stories. Only choose it when all players are adults who want this."
            ),
            inline=False,
        )
    return embed


async def open_modes(
    user: discord.Member | discord.User, guild_id: int
) -> tuple[discord.Embed, ModesView]:
    story = await modes.story_mode(guild_id)
    picture = await modes.picture_level(guild_id)
    hidden = await library.hidden(guild_id)
    return modes_embed(story, picture), ModesView(
        user, guild_id, story, picture, hidden
    )


class ModesView(BaseView):
    """Two lists; the freest story mode asks once more."""

    REQUIRED_PERMISSION = "administrator"

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int,
        story: StoryMode,
        picture: PictureLevel,
        hidden: list[Story],
    ) -> None:
        super().__init__(author)
        self.guild_id = guild_id
        self.hidden = hidden
        self.story, self.picture = story, picture
        self._fill()

    def _fill(self, *, asks: bool = False) -> None:
        self.clear_items()
        if asks:
            self.add_item(_OpenButton(self))
            self.add_item(_KeepButton(self))
            return
        self.add_item(
            _ModeSelect(self, "story_mode", "Stories", modes.STORY_MODES, self.story)
        )
        self.add_item(
            _ModeSelect(
                self, "picture_level", "Pictures", modes.PICTURE_LEVELS, self.picture
            )
        )

        if self.hidden:
            self.add_item(_HiddenSelect(self))

    async def redraw(
        self, interaction: discord.Interaction, *, asks: bool = False
    ) -> None:
        self._fill(asks=asks)
        await safe_edit(
            interaction,
            embed=modes_embed(self.story, self.picture, asks=asks),
            view=self,
        )

    async def save(
        self, interaction: discord.Interaction, name: str, value: str
    ) -> None:
        if not await safe_defer(interaction):
            return
        problem = ""
        try:
            await SettingsMutationPipeline().set_value(
                interaction.guild, SUBSYSTEM, name, value, interaction.user
            )
        except UnauthorizedSettingsMutationError:
            problem = "Only server admins can change this."
        except SettingsMutationError:
            logger.warning("adventure mode not saved", exc_info=True)
            problem = "That could not be saved, so nothing changed. Try it again."
        self.story = await modes.story_mode(self.guild_id)
        self.picture = await modes.picture_level(self.guild_id)
        self.hidden = await library.hidden(self.guild_id)
        await self.redraw(interaction)
        if problem:
            await safe_followup(interaction, f"❌ {problem}", ephemeral=True)


class _ModeSelect(discord.ui.Select):
    def __init__(
        self, panel: ModesView, name: str, title: str, about: dict, chosen: object
    ) -> None:
        super().__init__(
            placeholder=title,
            options=[
                discord.SelectOption(
                    label=f"{title}: {it.label}",
                    value=key.value,
                    emoji=it.emoji,
                    description=it.line[:100],
                    default=key is chosen,
                )
                for key, it in about.items()
            ],
        )
        self.panel, self.setting = panel, name

    async def callback(self, interaction: discord.Interaction) -> None:
        value = self.values[0]
        if value == StoryMode.OPEN.value and self.panel.story is not StoryMode.OPEN:
            await self.panel.redraw(interaction, asks=True)
            return
        await self.panel.save(interaction, self.setting, value)


class _HiddenSelect(discord.ui.Select):
    """Hidden stories still count for the most a server can keep."""

    def __init__(self, panel: ModesView) -> None:
        super().__init__(
            placeholder="Remove a hidden story",
            options=[
                discord.SelectOption(
                    label=story.title[:100],
                    value=story.key,
                    emoji="🗑️",
                    description=f"Hidden: {modes.STORY_MODES[story.mode].label}",
                )
                for story in panel.hidden[:25]
            ],
        )
        self.panel = panel

    async def callback(self, interaction: discord.Interaction) -> None:
        story = next(s for s in self.panel.hidden if s.key == self.values[0])
        self.panel.clear_items()
        self.panel.add_item(_RemoveButton(self.panel, story))
        self.panel.add_item(_KeepButton(self.panel))
        await safe_edit(
            interaction,
            embed=discord.Embed(
                title=f"Remove {story.title[:200]}?",
                description="The story and its pictures are gone for good.",
                color=ADVENTURE_COLOR,
            ),
            view=self.panel,
        )


class _RemoveButton(discord.ui.Button):
    def __init__(self, panel: ModesView, story: Story) -> None:
        super().__init__(label="Remove it", emoji="🗑️", style=discord.ButtonStyle.danger)
        self.panel, self.story = panel, story

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction):
            return
        problem = ""
        try:
            await library.remove(self.panel.guild_id, self.story.key)
        except library.LibraryError as exc:
            problem = str(exc)
        self.panel.hidden = await library.hidden(self.panel.guild_id)
        await self.panel.redraw(interaction)
        if problem:
            await safe_followup(interaction, f"❌ {problem}", ephemeral=True)


class _OpenButton(discord.ui.Button):
    def __init__(self, panel: ModesView) -> None:
        super().__init__(
            label="Yes, turn on Open", emoji="🔥", style=discord.ButtonStyle.danger
        )
        self.panel = panel

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.panel.save(interaction, "story_mode", StoryMode.OPEN.value)


class _KeepButton(discord.ui.Button):
    def __init__(self, panel: ModesView) -> None:
        super().__init__(label="Keep it as it is", style=discord.ButtonStyle.secondary)
        self.panel = panel

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.panel.redraw(interaction)


__all__ = ["ModesView", "modes_embed", "open_modes"]

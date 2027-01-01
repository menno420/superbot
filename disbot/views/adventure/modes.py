"""``!adventuremode`` / ``/adventuremode``: how rough stories and pictures may get.

For the whole server or for one channel. The owner of the bot also finds the limits
of the AI here.
"""

from __future__ import annotations

import logging
from typing import Any

import discord

from config import is_platform_owner
from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services.adventure import library, limits, modes, places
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

_SAME = "same"  # as the server


async def open_modes(
    user: discord.Member | discord.User, guild: Any, channel: Any
) -> tuple[discord.Embed, ModesView]:
    """The page for the whole server; *channel* is where it was asked for."""
    view = ModesView(user, guild, places.place_id(channel))
    await view.load()
    return view.embed(), view


class ModesView(BaseView):
    """The choices of the whole server, or of one channel; Open asks once more."""

    REQUIRED_PERMISSION = "administrator"

    def __init__(
        self, author: discord.Member | discord.User, guild: Any, here: int | None
    ) -> None:
        super().__init__(author)
        self.guild, self.here = guild, here
        self.channel_id: int | None = None  # None: the whole server
        self.story, self.picture = (
            modes.DEFAULT_STORY_MODE,
            modes.DEFAULT_PICTURE_LEVEL,
        )
        self.own: dict[str, str] = {}
        self.places: places.Places = {}
        self.hidden: list[Story] = []
        self.limits = limits.DEFAULT

    async def load(self) -> None:
        """Read what counts for the chosen place, and fill the page."""
        guild_id = self.guild.id
        self.places = await places.of_guild(guild_id)
        self.own = self.places.get(self.channel_id or 0, {})
        self.story = await modes.story_mode(guild_id, self.channel_id)
        self.picture = await modes.picture_level(guild_id, self.channel_id)
        self.hidden = await library.hidden(guild_id)
        self.limits = await limits.of_guild(guild_id)
        self._fill()

    def _fill(self, *, asks: bool = False) -> None:
        self.clear_items()
        if asks:
            self.add_item(_OpenButton(self))
            self.add_item(_KeepButton(self))
            return
        self.add_item(_ChannelSelect(self))
        self.add_item(
            _ModeSelect(self, places.STORY, "Stories", modes.STORY_MODES, self.story)
        )
        self.add_item(
            _ModeSelect(
                self, places.PICTURE, "Pictures", modes.PICTURE_LEVELS, self.picture
            )
        )
        if self.hidden and self.channel_id is None:
            self.add_item(_HiddenSelect(self))
        if self.channel_id is not None:
            self.add_item(_PlaceButton(self, None, "Whole server", "🏠"))
        elif self.here is not None:
            self.add_item(_PlaceButton(self, self.here, "Only this channel", "📍"))
        if is_platform_owner(self._author.id):
            self.add_item(_LimitsButton(self))

    def embed(self, *, asks: bool = False) -> discord.Embed:
        def lines(about: dict, name: str, chosen: object) -> str:
            mark = (
                " ✅"
                if self.channel_id is None or name in self.own
                else " ✅ (same as the server)"
            )
            return "\n".join(
                f"{it.emoji} **{it.label}**{mark if key is chosen else ''}: {it.line}"
                for key, it in about.items()
            )

        where = (
            "**the whole server**"
            if self.channel_id is None
            else f"<#{self.channel_id}> and its threads"
        )
        embed = discord.Embed(
            title="🎚️ Adventure mode",
            description=(
                f"You are choosing for {where}. How rough may adventures get there? "
                "Changes count from the next turn, also in games that are going on."
            ),
            color=ADVENTURE_COLOR,
        )
        embed.add_field(
            name="Stories by the AI",
            value=lines(modes.STORY_MODES, places.STORY, self.story),
            inline=False,
        )
        embed.add_field(
            name="Pictures, also with /imagine",
            value=lines(modes.PICTURE_LEVELS, places.PICTURE, self.picture),
            inline=False,
        )
        if self.channel_id is None and self.places:
            embed.add_field(
                name="Channels with their own mode",
                value=_places_text(self.places),
                inline=False,
            )
        embed.add_field(
            name="Good to know",
            value=(
                f"{modes.NEVER}\n"
                "The AI can still turn down an idea by itself. A story only shows in "
                "channels whose mode allows it."
            ),
            inline=False,
        )
        embed.add_field(name="AI limits", value=self.limits.words(), inline=False)
        if asks:
            embed.add_field(
                name="🔥 Turn on Open?",
                value=(
                    "Everybody who can play there may then read brutal and shocking "
                    "stories. Only choose it when all players are adults who want "
                    "this."
                ),
                inline=False,
            )
        return embed

    async def redraw(
        self, interaction: discord.Interaction, *, asks: bool = False
    ) -> None:
        self._fill(asks=asks)
        await safe_edit(interaction, embed=self.embed(asks=asks), view=self)

    async def show(
        self, interaction: discord.Interaction, channel_id: int | None
    ) -> None:
        """Turn to another channel, or to the whole server."""
        if not await safe_defer(interaction):
            return
        self.channel_id = channel_id
        await self.load()
        await self.redraw(interaction)

    async def save(
        self, interaction: discord.Interaction, name: str, value: str | None
    ) -> None:
        if not await safe_defer(interaction):
            return
        problem = ""
        try:
            if self.channel_id is not None:
                await places.choose(
                    self.guild.id, self.channel_id, name, value, interaction.user.id
                )
            else:
                await SettingsMutationPipeline().set_value(
                    interaction.guild, SUBSYSTEM, name, value, interaction.user
                )
        except UnauthorizedSettingsMutationError:
            problem = "Only server admins can change this."
        except (SettingsMutationError, ValueError):
            logger.warning("adventure mode not saved", exc_info=True)
            problem = "That could not be saved, so nothing changed. Try it again."
        await self.load()
        await self.redraw(interaction)
        if problem:
            await safe_followup(interaction, f"❌ {problem}", ephemeral=True)


def _places_text(found: places.Places) -> str:
    """One line for each channel, as many as fit."""
    lines: list[str] = []
    for channel_id, own in found.items():
        parts = []
        if places.STORY in own:
            parts.append(
                f"stories {modes.STORY_MODES[StoryMode(own[places.STORY])].label}"
            )
        if places.PICTURE in own:
            level = PictureLevel(own[places.PICTURE])
            parts.append(f"pictures {modes.PICTURE_LEVELS[level].label}")
        line = f"<#{channel_id}>: {', '.join(parts)}"
        if sum(len(text) + 1 for text in lines) + len(line) > 980:
            lines.append(f"…and {len(found) - len(lines)} more")
            break
        lines.append(line)
    return "\n".join(lines)


class _ChannelSelect(discord.ui.ChannelSelect):
    def __init__(self, panel: ModesView) -> None:
        super().__init__(
            placeholder="Choose for one channel…",
            channel_types=[
                discord.ChannelType.text,
                discord.ChannelType.news,
                discord.ChannelType.voice,
                discord.ChannelType.forum,
            ],
            default_values=(
                [
                    discord.SelectDefaultValue(
                        id=panel.channel_id,
                        type=discord.SelectDefaultValueType.channel,
                    )
                ]
                if panel.channel_id is not None
                else []
            ),
            row=0,
        )
        self.panel = panel

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.panel.show(interaction, self.values[0].id)


class _PlaceButton(discord.ui.Button):
    def __init__(
        self, panel: ModesView, channel_id: int | None, label: str, emoji: str
    ) -> None:
        super().__init__(
            label=label, emoji=emoji, style=discord.ButtonStyle.secondary, row=4
        )
        self.panel, self.channel_id = panel, channel_id

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.panel.show(interaction, self.channel_id)


class _LimitsButton(discord.ui.Button):
    """Only for the owner of the bot, who pays for the AI."""

    def __init__(self, panel: ModesView) -> None:
        super().__init__(
            label="AI limits", emoji="🔢", style=discord.ButtonStyle.secondary, row=4
        )
        self.panel = panel

    async def callback(self, interaction: discord.Interaction) -> None:
        if is_platform_owner(interaction.user.id):
            await interaction.response.send_modal(_LimitsBox(self.panel))


class _LimitsBox(discord.ui.Modal, title="AI limits of this server"):
    def __init__(self, panel: ModesView) -> None:
        super().__init__(timeout=600)
        self.panel = panel
        self.boxes: dict[str, discord.ui.TextInput] = {}
        for name, (label, most) in limits.FIELDS.items():
            box: discord.ui.TextInput = discord.ui.TextInput(
                label=f"{label} (0 to {most})",
                default=str(getattr(panel.limits, name)),
                max_length=4,
            )
            self.boxes[name] = box
            self.add_item(box)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not is_platform_owner(interaction.user.id):
            return
        if not await safe_defer(interaction):
            return
        problem = ""
        try:
            await limits.choose(
                self.panel.guild.id,
                {name: box.value for name, box in self.boxes.items()},
                interaction.user.id,
            )
        except ValueError as exc:
            problem = str(exc)
        await self.panel.load()
        await self.panel.redraw(interaction)
        if problem:
            await safe_followup(interaction, f"❌ {problem}", ephemeral=True)


class _ModeSelect(discord.ui.Select):
    def __init__(
        self, panel: ModesView, name: str, title: str, about: dict, chosen: object
    ) -> None:
        in_channel = panel.channel_id is not None
        own = not in_channel or name in panel.own
        options = [
            discord.SelectOption(
                label=f"{title}: {it.label}",
                value=key.value,
                emoji=it.emoji,
                description=it.line[:100],
                default=own and key is chosen,
            )
            for key, it in about.items()
        ]
        if in_channel:
            options.append(
                discord.SelectOption(
                    label=f"{title}: same as the server",
                    value=_SAME,
                    emoji="🏠",
                    default=not own,
                )
            )
        super().__init__(placeholder=title, options=options)
        self.panel, self.setting = panel, name

    async def callback(self, interaction: discord.Interaction) -> None:
        value = self.values[0]
        if value == StoryMode.OPEN.value and self.panel.story is not StoryMode.OPEN:
            await self.panel.redraw(interaction, asks=True)
            return
        await self.panel.save(
            interaction, self.setting, None if value == _SAME else value
        )


class _HiddenSelect(discord.ui.Select):
    """Stories that no channel shows still count for the most a server can keep."""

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
                for story in panel.hidden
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
            await library.remove(self.panel.guild.id, self.story.key)
        except library.LibraryError as exc:
            problem = str(exc)
        await self.panel.load()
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


__all__ = ["ModesView", "open_modes"]

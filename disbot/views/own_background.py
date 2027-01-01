"""Having the AI make a background for this server: describe, look, then use it.

Opened from the Style page by somebody who may change the style. A picture counts as
one of that person's pictures of the day and passes the same safety checks as
``/imagine``. Nothing is kept before **Use this**.
"""

from __future__ import annotations

import io

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import ai_gateway
from services import score_picture_service as pictures
from services import server_background_service as own
from services.adventure.modes import calm_picture_level
from services.settings_mutation import SettingsMutationError, SettingsMutationPipeline
from utils import scenes
from utils.ui_constants import SUCCESS_COLOR, UTILITY_COLOR
from views.ai.image_generation import denial
from views.base import BaseView

_FILENAME = "background.jpg"
_NOT_ALLOWED = "Only server admins can change the style."
_FULL = (
    f"This server has {own.MOST} backgrounds of its own already. Choose one on the "
    "Style page and press Remove first."
)


class DescribeModal(discord.ui.Modal, title="A background by the AI"):  # type: ignore[call-arg]
    """What it should show, and what to call it."""

    description: discord.ui.TextInput = discord.ui.TextInput(
        label="What should it show?",
        placeholder="A floating island with waterfalls at sunset, painted like a storybook",
        style=discord.TextStyle.paragraph,
        min_length=5,
        max_length=own.MAX_DESCRIPTION,
    )
    name: discord.ui.TextInput = discord.ui.TextInput(
        label="Its name in the menu",
        placeholder="Floating island",
        max_length=own.MAX_NAME,
    )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
        await make(
            interaction,
            str(self.description.value),
            own.clean_name(str(self.name.value)),
        )


async def make(interaction: discord.Interaction, description: str, name: str) -> None:
    """Have it made and show it; every problem is said in plain words."""
    guild = interaction.guild
    if guild is None or not await pictures.may_choose(interaction.user, guild):
        await safe_followup(interaction, _NOT_ALLOWED, ephemeral=True)
        return
    # Before a picture is spent on it.
    if len(await own.of_server(guild.id)) >= own.MOST:
        await safe_followup(interaction, _FULL, ephemeral=True)
        return
    result = await ai_gateway.execute_image(
        ai_gateway.ImageRequest(
            request_id=interaction.id,
            guild_id=guild.id,
            user_id=interaction.user.id,
            profile=ai_gateway.ImageProfile.QUALITY,
            prompt=own.prompt_for(description),
            level=await calm_picture_level(guild.id),
        ),
    )
    if result.image is None or result.status != "success":
        await safe_followup(interaction, denial(result), ephemeral=True)
        return
    image = await own.shrink(result.image.data)
    view = MadeView(interaction.user, description, name, image)
    embed, file = await view.example()
    more = {"file": file} if file is not None else {}
    view.message = await safe_followup(
        interaction,
        embed=embed,
        view=view,
        ephemeral=True,
        **more,
    )


class MadeView(BaseView):
    """**Use this**, **Try again** or **Cancel** under a picture nobody else sees yet."""

    STANDARD_NAV = False

    def __init__(
        self,
        author: discord.Member | discord.User,
        description: str,
        name: str,
        image: bytes,
    ) -> None:
        super().__init__(author, timeout=600)
        self.description = description
        self.name = name
        self.image = image

    async def example(self) -> tuple[discord.Embed, discord.File | None]:
        from views.score_style import example_on

        scene = scenes.from_picture("own:0", self.name, self.image, 0)
        data = await pictures.draw(lambda: example_on(scene)) if scene else None
        embed = discord.Embed(
            title=f"🖼️ {self.name}",
            description="An example of how it looks. Nothing is saved yet.\n"
            "-# Try again makes a new one, and counts as another of your pictures.",
            color=UTILITY_COLOR,
        )
        if data is None:
            return embed, None
        embed.set_image(url=f"attachment://{_FILENAME}")
        return embed, discord.File(io.BytesIO(data), _FILENAME)

    @discord.ui.button(label="Use this", emoji="✅", style=discord.ButtonStyle.success)
    async def use(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        if not await safe_defer(interaction):
            return
        guild = interaction.guild
        if guild is None or not await pictures.may_choose(interaction.user, guild):
            await safe_followup(interaction, _NOT_ALLOWED, ephemeral=True)
            return
        self.stop()
        key = await own.keep(guild.id, self.name, self.image, interaction.user.id)
        if key is None:
            await safe_followup(interaction, _FULL, ephemeral=True)
            return
        try:
            await SettingsMutationPipeline().set_value(
                guild,
                pictures.SUBSYSTEM,
                pictures.SETTING,
                key,
                interaction.user,
            )
        except SettingsMutationError:
            await own.remove(guild.id, key)
            await safe_followup(
                interaction,
                "That could not be saved. Please try again.",
                ephemeral=True,
            )
            return
        embed, file = await self.example()
        embed.title = f"✅ {self.name} is the background of this server now"
        embed.description = (
            "Rankings, quizzes and member cards use it. Members can choose it for "
            "their own card too. **Style** under a leaderboard changes or removes it."
        )
        embed.color = SUCCESS_COLOR
        await safe_edit(
            interaction,
            embed=embed,
            view=discord.ui.View(),
            attachments=[file] if file is not None else [],
        )

    @discord.ui.button(
        label="Try again",
        emoji="🔄",
        style=discord.ButtonStyle.secondary,
    )
    async def again(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        if await safe_defer(interaction, ephemeral=True, thinking=True):
            await make(interaction, self.description, self.name)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        if not await safe_defer(interaction):
            return
        self.stop()
        embed = discord.Embed(
            description="Nothing was saved. The style of the server is the same.",
            color=UTILITY_COLOR,
        )
        await safe_edit(
            interaction,
            embed=embed,
            view=discord.ui.View(),
            attachments=[],
        )


__all__ = ["DescribeModal", "MadeView", "make"]

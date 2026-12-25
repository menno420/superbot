"""Choosing the background of your own member card: look first, then use it."""

from __future__ import annotations

import io

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import member_card_service as cards
from services import server_background_service
from utils.member_card import MemberFacts
from utils.scenes import SCENES
from utils.ui_constants import INFO_COLOR, SUCCESS_COLOR
from views.base import BaseView

_FILE_NAME = "example.jpg"


class _Pick(discord.ui.Select):  # type: ignore[type-arg]
    def __init__(self, chosen: str, ours: list[tuple[str, str]]) -> None:
        super().__init__(
            placeholder="Look at a background…",
            options=[
                discord.SelectOption(
                    label="The style of this server",
                    value=cards.SERVER_STYLE,
                    emoji="🏠",
                    default=chosen == cards.SERVER_STYLE,
                ),
                *(
                    discord.SelectOption(
                        label=scene.label,
                        value=scene.key,
                        emoji=scene.emoji,
                        default=chosen == scene.key,
                    )
                    for scene in SCENES.values()
                ),
                *(
                    discord.SelectOption(
                        label=name,
                        value=key,
                        emoji="🖼️",
                        description="Made for this server",
                        default=chosen == key,
                    )
                    for key, name in ours
                ),
            ],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view: BackgroundView = self.view  # type: ignore[assignment]
        if not await safe_defer(interaction):
            return
        view.show(self.values[0])
        embed, file = await view.example()
        await safe_edit(
            interaction,
            embed=embed,
            view=view,
            attachments=[file] if file is not None else [],
        )


class BackgroundView(BaseView):
    """Only for the member whose card it is. Nothing is saved before **Use this**."""

    STANDARD_NAV = False

    def __init__(
        self,
        member: discord.Member,
        about: MemberFacts,
        chosen: str,
        ours: list[tuple[str, str]] | None = None,
    ) -> None:
        super().__init__(member, timeout=300)
        self.member = member
        self.about = about
        self.ours = ours or []
        self.saved = chosen
        self.show(chosen)

    def show(self, background: str) -> None:
        self.background = background
        for item in list(self.children):
            if isinstance(item, _Pick):
                self.remove_item(item)
        self.add_item(_Pick(background, self.ours))
        self.use.disabled = background == self.saved

    async def example(self) -> tuple[discord.Embed, discord.File | None]:
        data = await cards.picture(self.member, self.about, background=self.background)
        embed = discord.Embed(
            title="🖼️ The background of your card",
            description="Pick one to see your card on it. **Use this** keeps it, "
            "in this server.",
            color=INFO_COLOR,
        )
        if data is None:
            return embed, None
        embed.set_image(url=f"attachment://{_FILE_NAME}")
        return embed, discord.File(io.BytesIO(data), _FILE_NAME)

    @discord.ui.button(label="Use this", style=discord.ButtonStyle.success, row=1)
    async def use(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        if not await safe_defer(interaction):
            return
        if not await cards.choose_background(self.member, self.background):
            await safe_followup(
                interaction,
                "That could not be saved. Please try again.",
                ephemeral=True,
            )
            return
        self.saved = self.background
        self.use.disabled = True
        embed, file = await self.example()
        embed.title = "✅ This is your background now"
        embed.description = (
            "`!profile` shows your card with it. You can change it again here."
        )
        embed.color = SUCCESS_COLOR
        await safe_edit(
            interaction,
            embed=embed,
            view=self,
            attachments=[file] if file is not None else [],
        )


async def open_backgrounds(
    interaction: discord.Interaction, member: discord.Member
) -> None:
    """Answer a press with the private picker."""
    if not await safe_defer(interaction, ephemeral=True, thinking=True):
        return
    about, _hidden = await cards.facts(member, member)
    view = BackgroundView(
        member,
        about,
        await cards.background_of(member),
        await server_background_service.of_server(member.guild.id),
    )
    embed, file = await view.example()
    more = {"file": file} if file is not None else {}
    view.message = await safe_followup(
        interaction,
        embed=embed,
        view=view,
        ephemeral=True,
        **more,
    )


__all__ = ["BackgroundView", "open_backgrounds"]

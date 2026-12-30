"""The member card in Discord: the picture, and for staff a private button behind it."""

from __future__ import annotations

import io
from typing import Any

import discord

from core.runtime.guild_resources import resolve_member
from core.runtime.interaction_helpers import safe_defer, safe_followup
from core.runtime.ui_permissions import member_access_snapshot
from services import member_card_service as cards
from services import portrait_service
from services.score_picture_service import may_attach
from utils.member_card import MemberFacts
from utils.ui_constants import INFO_COLOR
from views.base import BaseView

FILE_NAME = "member.jpg"


class MemberCardView(BaseView):
    """The buttons under a card. Each reads the right again when it is pressed."""

    STANDARD_NAV = False

    def __init__(
        self,
        viewer: discord.Member | discord.User,
        member: discord.Member,
        *,
        staff: bool,
        pictures: bool = True,
        portraits: bool = False,
        has_portrait: bool = False,
    ) -> None:
        super().__init__(viewer, timeout=300)
        self.member = member
        if member.id != viewer.id:
            self.remove_item(self.character)
            self.remove_item(self.personal)
        if member.id != viewer.id or not pictures:
            self.remove_item(self.background)
        if member.id != viewer.id or not (portraits and pictures):
            self.remove_item(self.portrait)
        if member.id == viewer.id or not has_portrait:
            self.remove_item(self.report)
        if not staff:
            self.remove_item(self.staff_view)

    @discord.ui.button(label="My SuperBot", style=discord.ButtonStyle.primary)
    async def personal(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        from views.profile.profile_view import open_personal

        await open_personal(interaction)

    @discord.ui.button(
        label="My character",
        emoji="🧝",
        style=discord.ButtonStyle.secondary,
    )
    async def character(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        from views.mining.character_hub import MiningCharacterHubView
        from views.mining.character_panel import build_character_card

        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
        guild = self.member.guild
        embed, card = await build_character_card(
            interaction.user.id,
            guild.id,
            name=self.member.display_name,
        )
        more: dict[str, Any] = {"file": card} if card is not None else {}
        view = MiningCharacterHubView(interaction.user, guild.id)
        view.message = await safe_followup(
            interaction,
            embed=embed,
            view=view,
            ephemeral=True,
            **more,
        )

    @discord.ui.button(
        label="Background",
        emoji="🖼️",
        style=discord.ButtonStyle.secondary,
    )
    async def background(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        from views.members.background import open_backgrounds

        await open_backgrounds(interaction, self.member)

    @discord.ui.button(label="Portrait", emoji="🎨", row=1)
    async def portrait(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        from views.members.portrait import open_portrait

        await open_portrait(interaction)

    @discord.ui.button(label="Report portrait", emoji="🚩", row=1)
    async def report(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        from views.members.portrait import report

        await report(interaction, self.member)

    @discord.ui.button(
        label="Staff view",
        emoji="🛡️",
        style=discord.ButtonStyle.secondary,
    )
    async def staff_view(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
        if not await cards.may_see_more(interaction.user, interaction.guild):
            await safe_followup(interaction, "This is only for staff.", ephemeral=True)
            return
        embed = discord.Embed(
            title=f"🛡️ {self.member.display_name}",
            description=self.member.mention,
            color=INFO_COLOR,
        )
        for name, value in await cards.staff_facts(self.member):
            embed.add_field(name=name, value=value[:1024], inline=len(value) < 40)
        embed.set_footer(text="Only you see this.")
        more: dict[str, Any] = {}
        portrait = await portrait_service.of(self.member.guild.id, self.member.id)
        guild = interaction.guild
        viewer = resolve_member(guild, interaction.user.id) if guild else None
        snapshot = member_access_snapshot(viewer) if viewer is not None else None
        if (
            guild is None
            or viewer is None
            or not await cards.may_see_more(viewer, guild)
            or guild.unavailable
            or (current := resolve_member(guild, interaction.user.id)) is None
            or member_access_snapshot(current) != snapshot
        ):
            await safe_followup(interaction, "This is only for staff.", ephemeral=True)
            return
        if portrait is not None:
            from views.members.portrait import FILE_NAME as PORTRAIT
            from views.members.portrait import StaffPortraitView

            embed.set_image(url=f"attachment://{PORTRAIT}")
            embed.add_field(
                name="Portrait",
                value="⚠️ Reported, hidden from others"
                if portrait.reported
                else "Shown",
            )
            more = {
                "file": discord.File(io.BytesIO(portrait.image), PORTRAIT),
                "view": StaffPortraitView(
                    interaction.user, self.member, reported=portrait.reported
                ),
            }
        await safe_followup(interaction, embed=embed, ephemeral=True, **more)


def _in_words(about: MemberFacts) -> str:
    """The same card as text, for a server or a channel without pictures."""
    lines = [f"*{about.title}*"] if about.title else []
    if about.level is not None:
        lines.append(
            f"**Level {about.level:,}**, {about.xp:,} / {about.xp_needed:,} XP"
        )
    lines += [f"{label}: **{value}**" for label, value in about.facts]
    return "\n".join(lines)


async def _offers_portrait(member: discord.Member, viewer: discord.abc.User) -> bool:
    """The button on your own card: where one can be made, or there is one to remove."""
    guild_id = member.guild.id
    if member.id != viewer.id or not await portrait_service.is_on(guild_id):
        return False
    return (
        await portrait_service.ai_is_on(guild_id)
        or await portrait_service.of(guild_id, member.id) is not None
    )


async def build_card(
    member: discord.Member,
    viewer: discord.Member | discord.User,
    channel: object,
    *,
    private: bool = False,
) -> tuple[discord.Embed, discord.File | None, MemberCardView | None]:
    """The card of ``member`` for ``viewer``, ready to send."""
    about, hidden = await cards.facts(member, viewer, private=private)
    embed = discord.Embed(description=member.mention, color=INFO_COLOR)
    if hidden:
        embed.set_footer(text="This member keeps their level and rank private.")
    file = None
    data = None
    if may_attach(channel, member.guild):
        data = await cards.picture(member, about)
    if data is None:
        embed.title = member.display_name
        embed.description = f"{member.mention}\n{_in_words(about)}"
        embed.set_thumbnail(url=member.display_avatar.url)
    else:
        file = discord.File(io.BytesIO(data), FILE_NAME)
        embed.set_image(url=f"attachment://{FILE_NAME}")
    view = MemberCardView(
        viewer,
        member,
        staff=await cards.may_see_more(viewer, member.guild),
        pictures=data is not None,
        portraits=await _offers_portrait(member, viewer),
        has_portrait=data is not None
        and await portrait_service.for_card(member.guild.id, member.id) is not None,
    )
    return embed, file, view if view.children else None


__all__ = ["FILE_NAME", "MemberCardView", "build_card"]

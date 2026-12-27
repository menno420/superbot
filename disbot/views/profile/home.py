"""My SuperBot: what is yours here first, the settings one press further."""

from __future__ import annotations

import io

import discord

from core.runtime.ai.routing import intelligence_rollout
from core.runtime.interaction_helpers import safe_defer, safe_edit
from services import member_card_service, my_superbot
from services.my_superbot import Collection, Home
from services.score_picture_service import may_attach
from utils.progress import bar, count_bar
from utils.ui_constants import INFO_COLOR
from views.navigation import help_nav_attachments
from views.profile.menu import PersonalPage, Picker, catalog, launch, show_menu

FILE_NAME = "me.jpg"
_NAMED = 4


def home_embed(member: discord.abc.User, about: Home) -> discord.Embed:
    """The page in words. The picture above it adds nothing that is not here."""
    embed = discord.Embed(title=f"👋 Hello, {member.display_name}", color=INFO_COLOR)
    lines = []
    if about.about is not None and about.about.level is not None:
        xp, needed = about.about.xp, about.about.xp_needed
        lines.append(
            f"**Level {about.about.level:,}** · {bar(xp, needed)} "
            f"{xp:,} of {needed:,} XP"
        )
    lines.append("-# Only you see this page. It is about this server.")
    embed.description = "\n".join(lines)
    if about.adventures:
        from views.adventure.menu import in_progress

        embed.add_field(
            name="Pick up where you left off",
            value="\n".join(in_progress(game) for game in about.adventures[:3])
            + (
                f"\nAnd {len(about.adventures) - 3} more under **My adventures**."
                if len(about.adventures) > 3
                else ""
            ),
            inline=False,
        )
    if about.ready:
        embed.add_field(
            name="Ready to collect", value="\n".join(about.ready), inline=False
        )
    started = [one for one in about.collections if one.have]
    if started:
        embed.add_field(
            name="Your collections",
            value="\n".join(
                f"{one.emoji} {one.name} · {count_bar(one.have, one.total)}"
                for one in started
            ),
            inline=False,
        )
    if about.favourites:
        embed.add_field(
            name="★ Favorites",
            value=" · ".join(about.favourites.values()),
            inline=False,
        )
    if not (about.adventures or started or about.favourites):
        embed.add_field(
            name="Nothing started yet",
            value=(
                "Your adventures, collections and favorites show up here. Try "
                "**My menu**, or read the **Guide**."
            ),
            inline=False,
        )
    return embed


def collections_embed(found: list[Collection]) -> discord.Embed:
    """How far each collection is, by part, and what can be found next."""
    embed = discord.Embed(title="📖 My collections", color=INFO_COLOR)
    if not found:
        embed.description = "There is nothing to collect here right now."
    for one in found:
        lines = [count_bar(one.have, one.total)]
        lines += [
            f"-# {part.name} · {count_bar(part.have, part.total)}"
            for part in one.groups
        ]
        if one.within_reach:
            more = len(one.within_reach) - _NAMED
            lines.append(
                "You can catch now: "
                + ", ".join(one.within_reach[:_NAMED])
                + (f" and {more} more" if more > 0 else "")
            )
        if one.best:
            lines.append(f"Heaviest catch: {one.best}")
        embed.add_field(
            name=f"{one.emoji} {one.name}", value="\n".join(lines), inline=False
        )
    embed.set_footer(text="Only you see this page.")
    return embed


class _Play(discord.ui.Button):  # type: ignore[type-arg]
    def __init__(self, one: Collection) -> None:
        super().__init__(
            label=f"Open {one.name.lower()}",
            emoji=one.emoji,
            style=discord.ButtonStyle.primary,
            row=0,
        )
        self.game = one.game

    async def callback(self, interaction: discord.Interaction) -> None:
        await launch(interaction, self.game)


class CollectionsPage(PersonalPage):
    def __init__(
        self, author: discord.Member | discord.User, found: list[Collection]
    ) -> None:
        super().__init__(author)
        for one in found:
            self.add_item(_Play(one))


class MyHomeView(PersonalPage):
    """The front page. Each press reads again what this member may open."""

    def __init__(self, author: discord.Member | discord.User, about: Home) -> None:
        super().__init__(author)
        self.help_nav_card: discord.File | None = None
        self.remove_item(self.back_home)
        if about.favourites:
            self.add_item(Picker("open", "★ Open a favorite", about.favourites, 0))
        if not about.adventures:
            self.remove_item(self.adventures)
        if not about.collections:
            self.remove_item(self.collections)
        if not about.ready:
            self.remove_item(self.coins)

        if (
            not isinstance(author, discord.Member)
            or intelligence_rollout(author.guild.id) != "active"
        ):
            self.remove_item(self.answer_level)

    @discord.ui.button(label="AI answer level", row=1)
    async def answer_level(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        from views.profile.answer_level import show_answer_level

        await show_answer_level(interaction, build_home, "My SuperBot")

    @discord.ui.button(label="My menu", style=discord.ButtonStyle.primary, row=1)
    async def menu(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await show_menu(interaction)

    @discord.ui.button(label="My adventures", emoji="🗺️", row=1)
    async def adventures(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        from views.adventure.menu import show_adventures

        if "game:adventure" not in await catalog(interaction):
            await interaction.response.send_message(
                "Adventures are unavailable here. Try /help in a games channel.",
                ephemeral=True,
            )
            return
        await show_adventures(interaction)

    @discord.ui.button(label="My collections", emoji="📖", row=1)
    async def collections(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        if not await safe_defer(interaction):
            return
        found = await my_superbot.collections(
            interaction.user.id, interaction.guild_id or 0, await catalog(interaction)
        )
        await safe_edit(
            interaction,
            embed=collections_embed(found),
            view=CollectionsPage(interaction.user, found),
            attachments=[],
        )

    @discord.ui.button(label="Collect coins", emoji="🪙", row=1)
    async def coins(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await launch(interaction, "hub:economy")

    @discord.ui.button(label="Customize", row=2)
    async def customize(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await show_menu(interaction, editing=True)

    @discord.ui.button(label="My choices", emoji="⚙️", row=2)
    async def choices(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        from views.profile.profile_view import show_choices

        await show_choices(interaction)

    @discord.ui.button(label="Privacy & Data", emoji="🔒", row=2)
    async def privacy(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        from views.profile.menu import PrivacyPage, privacy_embed

        await interaction.response.edit_message(
            embed=privacy_embed(), view=PrivacyPage(interaction.user), attachments=[]
        )

    @discord.ui.button(label="Guide", emoji="❔", row=2)
    async def guide(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        from views.guide import open_guide

        await open_guide(interaction)

    @discord.ui.button(label="Refresh", emoji="🔄", row=2)
    async def refresh(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await show_home(interaction)


async def _picture(
    interaction: discord.Interaction, member: discord.Member, about: Home
) -> discord.File | None:
    if about.about is None or not may_attach(interaction.channel, member.guild):
        return None
    data = await member_card_service.picture(member, about.about)
    return discord.File(io.BytesIO(data), FILE_NAME) if data else None


async def build_home(
    interaction: discord.Interaction,
) -> tuple[discord.Embed, MyHomeView]:
    """The page of whoever presses; the picture, if any, is on ``view.help_nav_card``."""
    member = interaction.user
    if not isinstance(member, discord.Member):
        raise TypeError("My SuperBot is about a member of a server")
    about = await my_superbot.gather(member, await catalog(interaction))
    embed, view = home_embed(member, about), MyHomeView(member, about)
    card = await my_superbot.or_none(_picture(interaction, member, about), "picture")
    if card is not None:
        embed.set_image(url=f"attachment://{FILE_NAME}")
        view.help_nav_card = card
    return embed, view


async def show_home(interaction: discord.Interaction) -> None:
    """Put the front page in place of the private page that was pressed."""
    if not await safe_defer(interaction):
        return
    embed, view = await build_home(interaction)
    await safe_edit(
        interaction, embed=embed, view=view, attachments=help_nav_attachments(view)
    )


__all__ = [
    "CollectionsPage",
    "MyHomeView",
    "build_home",
    "collections_embed",
    "home_embed",
    "show_home",
]

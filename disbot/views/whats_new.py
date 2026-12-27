"""What's new: a private page for everybody, and the channel choice for admins."""

from __future__ import annotations

import logging

import discord

from core.runtime import guild_resources
from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import whats_new_service as service
from utils.ux_patterns.states import State
from utils.whats_new import news
from views.base import BaseView, interaction_is_admin

logger = logging.getLogger("bot.views.whats_new")

_ON_A_PAGE = 5
_ADMINS = "Only server admins can choose this."


class WhatsNewView(BaseView):
    """Page through the news; admins also choose a channel here."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        *,
        staff: bool,
        page: int = 0,
        in_server: bool = True,
    ) -> None:
        super().__init__(author, public=False, timeout=600)
        self.staff = staff
        self.in_server = in_server
        self.items = news(staff=staff)
        self.pages = max(1, -(-len(self.items) // _ON_A_PAGE))
        self.page = max(0, min(page, self.pages - 1))
        self._newer.disabled = self.page == 0
        self._older.disabled = self.page >= self.pages - 1
        if not (staff and in_server):
            self.remove_item(self._channel)

    def embed(self) -> discord.Embed:
        start = self.page * _ON_A_PAGE
        items = self.items[start : start + _ON_A_PAGE]
        if not items:
            return discord.Embed(
                title="What's new in SuperBot",
                description="I cannot show the news right now. Try again later.",
                color=State.UNKNOWN.color,
            )
        embed = service.news_embed(
            items, title="What's new in SuperBot", limit=service.ON_A_PAGE
        )
        for number, item in enumerate(items):
            field = embed.fields[number]
            features = service.about(item)
            line = service.when(item.date) + (f" · {features}" if features else "")
            embed.set_field_at(
                number,
                name=field.name,
                value=f"-# {service.short(line, 80)}\n{field.value}",
                inline=False,
            )
        embed.set_footer(text=f"Page {self.page + 1} of {self.pages}")
        return embed

    async def _turn(self, interaction: discord.Interaction, page: int) -> None:
        view = WhatsNewView(
            self._author, staff=self.staff, page=page, in_server=self.in_server
        )
        await interaction.response.edit_message(embed=view.embed(), view=view)
        self.stop()

    @discord.ui.button(label="◀ Newer", style=discord.ButtonStyle.secondary)
    async def _newer(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await self._turn(interaction, self.page - 1)

    @discord.ui.button(label="Older ▶", style=discord.ButtonStyle.secondary)
    async def _older(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await self._turn(interaction, self.page + 1)

    @discord.ui.button(
        label="Post news in a channel", style=discord.ButtonStyle.primary
    )
    async def _channel(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await show_choice(interaction)


def choice_embed(
    guild: discord.Guild, chosen: service.Choice, note: str = ""
) -> discord.Embed:
    """Where news goes now, and what each answer means."""
    channel = (
        guild_resources.resolve_channel(guild, channel_id=chosen.channel_id)
        if chosen.on
        else None
    )
    if not chosen.on:
        state, now = State.OFF, "Nowhere. Nothing is posted."
    elif trouble := service.problem(guild, channel):
        state, now = State.BLOCKED, trouble
    else:
        who = "everyone" if chosen.audience == service.EVERYONE else "staff"
        state, now = State.WORKING, f"{channel.mention}, for {who}."  # type: ignore[union-attr]
    embed = discord.Embed(
        title="Where should news about me go?",
        description=note or None,
        color=state.color,
    )
    embed.add_field(name=state.says("Now"), value=now, inline=False)
    embed.add_field(
        name="For everyone",
        value="A channel members read. Only things members can use.",
        inline=False,
    )
    embed.add_field(
        name="For staff",
        value="A staff channel. Also changes to setup and moderation.",
        inline=False,
    )
    embed.set_footer(
        text=(
            f"At most one post a day, after {service.POST_AFTER_HOUR}:00, without "
            "pings. Anyone can always read the news with /whatsnew."
        )
    )
    return embed


async def show_choice(interaction: discord.Interaction, note: str = "") -> None:
    """Replace the page with the choice, for an admin."""
    guild = interaction.guild
    if guild is None or not interaction_is_admin(interaction):
        await safe_followup(interaction, _ADMINS, ephemeral=True)
        return
    if not await safe_defer(interaction):  # fine when _save already did
        return
    chosen = await service.choice(guild.id)
    await safe_edit(
        interaction,
        embed=choice_embed(guild, chosen, note),
        view=ChoiceView(interaction.user, chosen),
    )


class ChoiceView(BaseView):
    def __init__(
        self, author: discord.Member | discord.User, chosen: service.Choice
    ) -> None:
        super().__init__(author, public=False, timeout=600)
        self._stop_news.disabled = not chosen.on

    async def _pick(self, interaction: discord.Interaction, audience: str) -> None:
        if not interaction_is_admin(interaction):
            await interaction.response.send_message(_ADMINS, ephemeral=True)
            return
        words = (
            "Pick a channel members read."
            if audience == service.EVERYONE
            else "Pick a staff channel."
        )
        await interaction.response.edit_message(
            embed=discord.Embed(
                title="Which channel?",
                description=f"{words} Nothing is posted right away.",
                color=State.PREPARED.color,
            ),
            view=PickView(self._author, audience),
        )
        self.stop()

    @discord.ui.button(label="For everyone", style=discord.ButtonStyle.primary)
    async def _everyone(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await self._pick(interaction, service.EVERYONE)

    @discord.ui.button(label="For staff", style=discord.ButtonStyle.primary)
    async def _staff(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await self._pick(interaction, service.STAFF)

    @discord.ui.button(label="Stop posting", style=discord.ButtonStyle.secondary)
    async def _stop_news(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await _save(interaction, service.OFF, None)

    @discord.ui.button(label="◀ News", style=discord.ButtonStyle.secondary)
    async def _news(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        view = WhatsNewView(self._author, staff=interaction_is_admin(interaction))
        await interaction.response.edit_message(embed=view.embed(), view=view)
        self.stop()


class _ChannelPick(discord.ui.ChannelSelect):  # type: ignore[type-arg]
    def __init__(self, audience: str) -> None:
        super().__init__(
            channel_types=[discord.ChannelType.text, discord.ChannelType.news],
            placeholder="Pick a channel…",
        )
        self.audience = audience

    async def callback(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        channel = (
            guild_resources.resolve_channel(guild, channel_id=self.values[0].id)
            if guild is not None
            else None
        )
        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message(
                "I cannot see that channel. Pick another one.", ephemeral=True
            )
            return
        await _save(interaction, self.audience, channel)


class PickView(BaseView):
    def __init__(self, author: discord.Member | discord.User, audience: str) -> None:
        super().__init__(author, public=False, timeout=600)
        self.add_item(_ChannelPick(audience))

    @discord.ui.button(label="Back", style=discord.ButtonStyle.secondary, row=1)
    async def _back(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await show_choice(interaction)


async def _save(
    interaction: discord.Interaction,
    audience: str,
    channel: discord.TextChannel | None,
) -> None:
    guild = interaction.guild
    if guild is None or not interaction_is_admin(interaction):
        await interaction.response.send_message(_ADMINS, ephemeral=True)
        return
    if channel is not None and (trouble := service.problem(guild, channel)):
        await interaction.response.send_message(trouble, ephemeral=True)
        return
    if not await safe_defer(interaction):
        return
    try:
        await service.save(guild, interaction.user, audience, channel)
    except Exception:
        logger.exception("whats_new: saving failed (guild=%s)", guild.id)
        await show_choice(
            interaction, "I could not save this. Look at **Now** and try again."
        )
        return
    if channel is None:
        note = "Saved. I stop posting news here."
    else:
        note = (
            f"Saved. The next news comes in {channel.mention}; nothing old is posted."
        )
        open_to_all = channel.permissions_for(guild.default_role).view_channel
        if audience == service.EVERYONE and not open_to_all:
            note += "\nMembers without a role cannot see that channel."
        elif audience == service.STAFF and open_to_all:
            note += "\nMembers can read that channel too."
    await show_choice(interaction, note)


async def open_whats_new(interaction: discord.Interaction) -> None:
    """Answer ``/whatsnew`` and the Help button privately."""
    in_server = interaction.guild is not None
    view = WhatsNewView(
        interaction.user,
        staff=in_server and interaction_is_admin(interaction),
        in_server=in_server,
    )
    await safe_followup(interaction, embed=view.embed(), view=view, ephemeral=True)


__all__ = [
    "ChoiceView",
    "PickView",
    "WhatsNewView",
    "choice_embed",
    "open_whats_new",
    "show_choice",
]

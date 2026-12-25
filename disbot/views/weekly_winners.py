"""The weekly winners: the post itself, and the page where staff turn it on.

The page opens with **Weekly winners** under a leaderboard and is private.
Choosing a channel saves at once; **Show an example** shows what the post would
look like with the scores of this week so far, to nobody else.
"""

from __future__ import annotations

import io
import logging
import secrets
from datetime import date, datetime, timedelta, timezone

import discord

from core.runtime import resources
from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from core.runtime.subsystem_schema import BindingKind
from services import score_picture_service as pictures
from services import score_service
from services import weekly_winners_service as winners
from services.binding_mutation import (
    BindingMutationError,
    BindingMutationPipeline,
    UnauthorizedBindingMutationError,
)
from services.weekly_winners_service import Winners
from utils.discord_retry import DISCORD_ERRORS, retry_connection
from utils.score_pictures import PictureRow
from utils.ui_constants import ECONOMY_COLOR, UTILITY_COLOR
from views.base import BaseView

logger = logging.getLogger("bot.views.weekly_winners")

_FILENAME = "winners.jpg"
_NAMES = 3  # of members who share a first place
_ADMINS_ONLY = "Only server admins can change the weekly winners."


# ------------------------------------------------------------------- the post


def week_text(monday: date) -> str:
    """The week in words, e.g. ``21 to 27 December``."""
    sunday = monday + timedelta(days=6)
    start = f"{monday.day}"
    if monday.month != sunday.month:
        start += f" {monday:%B}"
    return f"{start} to {sunday.day} {sunday:%B}"


def _names(user_ids: tuple[int, ...]) -> str:
    shown = ", ".join(f"<@{user_id}>" for user_id in user_ids[:_NAMES])
    more = len(user_ids) - _NAMES
    return f"{shown} and {more} more" if more > 0 else shown


def winners_embed(result: Winners, title: str, intro: str) -> discord.Embed:
    """Every ranking with its winner, and the best member overall."""
    lines = [intro, ""]
    for winner in result.first:
        provider = winner.provider
        lines.append(
            f"{provider.select_emoji or '🏅'} **{provider.select_label}** · "
            f"{_names(winner.user_ids)} · {winner.text}",
        )
    best = tuple(o.user_id for o in result.overall if o.place == 1)
    if best:
        points = result.overall[0].points
        lines += [
            "",
            f"⭐ **Best overall:** {_names(best)} with {points} points",
            "-# In every ranking, first place gives 3 points, second 2, third 1.",
        ]
    embed = discord.Embed(
        title=title,
        description="\n".join(lines),
        color=ECONOMY_COLOR,
    )
    embed.set_footer(text="A new week starts every Monday. See more: /leaderboard")
    return embed


async def build_post(
    guild: discord.Guild,
    channel: object,
    period: str,
    title: str,
    intro: str,
) -> tuple[discord.Embed, discord.File | None] | None:
    """The post, or ``None`` when nobody scored anything."""
    result = await winners.gather(guild, period)
    if not result.first:
        return None
    embed = winners_embed(result, title, intro)
    style = await pictures.load_style(guild.id)
    scene = pictures.scene_for(style)
    if scene is None or not pictures.may_attach(channel, guild):
        return embed, None
    picture = await pictures.ranking(
        guild,
        "Best of the week",
        [
            (
                row.user_id,
                PictureRow(
                    row.place,
                    resources.member_display(guild, row.user_id),
                    f"{row.points} points" if row.points != 1 else "1 point",
                ),
            )
            for row in result.overall
        ],
        scene,
    )
    if picture is None:
        return embed, None
    embed.set_image(url=f"attachment://{_FILENAME}")
    return embed, discord.File(io.BytesIO(picture), filename=_FILENAME)


def missing_rights(guild: discord.Guild, channel: object) -> list[str]:
    """What the bot still needs to post in this channel."""
    if guild.me is None or not hasattr(channel, "permissions_for"):
        return ["View Channel"]
    perms = channel.permissions_for(guild.me)
    needed = {
        "View Channel": perms.view_channel,
        "Send Messages": perms.send_messages,
        "Embed Links": perms.embed_links,
    }
    return [name for name, has in needed.items() if not has]


async def post_last_week(guild: discord.Guild, now: datetime) -> bool:
    """Post last week's winners once; ``True`` when a post went out.

    Without a channel, or without the rights to write there, the week is not
    taken: it still goes out when staff put that right in time.
    """
    channel_id = await winners.load_channel_id(guild.id)
    channel = guild.get_channel(channel_id) if channel_id else None
    if channel is None or missing_rights(guild, channel):
        return False

    async def render() -> tuple[discord.Embed, discord.File | None] | None:
        return await build_post(
            guild,
            channel,
            score_service.LAST_WEEK,
            "🏆 Winners of the week",
            f"This was the week of {week_text(winners.last_week(now))}. Well played!",
        )

    post = await render()
    if not await winners.claim(guild.id, now) or post is None:
        return False
    nonce = secrets.randbits(64)  # the same on every try: never posted twice

    async def _send() -> bool:
        nonlocal post
        # A retry may be seconds later. Rebuild both the text and the picture
        # from current standings, without claiming the week a second time.
        if post is None:
            if await winners.load_channel_id(guild.id) != channel_id or missing_rights(
                guild, channel
            ):
                return False
            post = await render()
            if post is None:
                return False
        embed, file = post
        post = None
        fields = {"file": file} if file is not None else {}
        await channel.send(  # type: ignore[union-attr]
            embed=embed,
            allowed_mentions=discord.AllowedMentions.none(),
            nonce=nonce,
            **fields,
        )
        return True

    try:
        return await retry_connection(_send)
    except DISCORD_ERRORS as exc:
        logger.warning("weekly winners: not posted in guild %s: %s", guild.id, exc)
        return False


# ------------------------------------------------------------------- the page


async def _page(guild: discord.Guild) -> tuple[discord.Embed, int | None]:
    channel_id = await winners.load_channel_id(guild.id)
    lines = [
        "Every Monday I post who won each ranking in the week before, and who did "
        "best overall. Nobody gets a ping.",
        "",
    ]
    if channel_id is None:
        lines.append("It is **off**. Choose a channel to turn it on.")
    else:
        channel = guild.get_channel(channel_id)
        lines.append(f"Channel: <#{channel_id}>")
        missing = missing_rights(guild, channel)
        if channel is None:
            lines.append("⚠️ That channel is gone, or I can't see it. Choose another.")
        elif missing:
            lines.append(f"⚠️ I still need {', '.join(missing)} there.")
        now = datetime.now(timezone.utc)
        if winners.is_time(now) and await winners.waiting([guild.id], now):
            lines.append("Next post: within a few minutes, about last week")
        else:
            lines.append(f"Next post: <t:{int(winners.next_time(now).timestamp())}:F>")
    embed = discord.Embed(
        title="🏆 Weekly winners",
        description="\n".join(lines),
        color=UTILITY_COLOR,
    )
    return embed, channel_id


async def open_winners(interaction: discord.Interaction) -> None:
    """Send the private page to somebody who may change it."""
    guild = interaction.guild
    if guild is None or not await safe_defer(interaction):
        return
    if not await pictures.may_choose(interaction.user, guild):
        await safe_followup(interaction, _ADMINS_ONLY, ephemeral=True)
        return
    embed, channel_id = await _page(guild)
    view = WinnersView(interaction.user, channel_id)
    view.message = await safe_followup(
        interaction,
        embed=embed,
        view=view,
        ephemeral=True,
    )


class WinnersView(BaseView):
    """Choose the channel, look at an example, or turn it off."""

    SUBSYSTEM = winners.SUBSYSTEM
    STANDARD_NAV = False  # a private extra page; the board stays open above it

    def __init__(
        self,
        author: discord.Member | discord.User,
        channel_id: int | None,
    ) -> None:
        super().__init__(author)
        self.add_item(_ChannelSelect(channel_id))
        self.turn_off.disabled = channel_id is None

    async def store(self, interaction: discord.Interaction, target: int | None) -> None:
        """Save the channel (already deferred) and show the page anew."""
        guild = interaction.guild
        if guild is None:
            return
        try:
            slot = (guild, winners.SUBSYSTEM, winners.BINDING, BindingKind.CHANNEL)
            if target is None:
                await BindingMutationPipeline().clear_binding(*slot, interaction.user)
            else:
                await BindingMutationPipeline().set_binding(
                    *slot,
                    target,
                    interaction.user,
                )
        except UnauthorizedBindingMutationError:
            await safe_followup(interaction, _ADMINS_ONLY, ephemeral=True)
            return
        except BindingMutationError:
            await safe_followup(
                interaction,
                "That could not be saved. Please try again.",
                ephemeral=True,
            )
            return
        embed, channel_id = await _page(guild)
        view = WinnersView(interaction.user, channel_id)
        view.message = interaction.message
        await safe_edit(interaction, embed=embed, view=view)

    @discord.ui.button(
        label="Show an example",
        emoji="👀",
        style=discord.ButtonStyle.primary,
        row=1,
    )
    async def example(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if not await safe_defer(interaction) or interaction.guild is None:
            return
        post = await build_post(
            interaction.guild,
            interaction.channel,
            score_service.WEEK,
            "👀 Example: this week so far",
            "Only you can see this. The real post comes when the week is over.",
        )
        if post is None:
            await safe_followup(
                interaction,
                "Nobody has scored anything this week yet, so there is nothing to show.",
                ephemeral=True,
            )
            return
        embed, file = post
        await safe_followup(interaction, embed=embed, file=file, ephemeral=True)

    @discord.ui.button(
        label="Turn off",
        style=discord.ButtonStyle.secondary,
        row=1,
    )
    async def turn_off(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if await safe_defer(interaction):
            await self.store(interaction, None)


class _ChannelSelect(discord.ui.ChannelSelect):
    def __init__(self, channel_id: int | None) -> None:
        super().__init__(
            placeholder="Choose the channel",
            channel_types=[discord.ChannelType.text, discord.ChannelType.news],
            default_values=(
                [
                    discord.SelectDefaultValue(
                        id=channel_id,
                        type=discord.SelectDefaultValueType.channel,
                    ),
                ]
                if channel_id
                else []
            ),
            # Discord puts a ✕ in the box; without this it empties the box but
            # never tells us, and the post would stay on.
            min_values=0,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if not await safe_defer(interaction) or not isinstance(view, WinnersView):
            return
        await view.store(interaction, self.values[0].id if self.values else None)


class WinnersButton(discord.ui.Button):
    """Opens the page; put it only where the member may change it."""

    def __init__(self, row: int) -> None:
        super().__init__(
            label="Weekly winners",
            emoji="🏆",
            style=discord.ButtonStyle.secondary,
            row=row,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        await open_winners(interaction)


__all__ = [
    "WinnersButton",
    "WinnersView",
    "build_post",
    "missing_rights",
    "open_winners",
    "post_last_week",
    "week_text",
    "winners_embed",
]

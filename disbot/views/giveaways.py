"""Giveaway message: the embed and its public Enter button.

:class:`GiveawayEntryView` is an anchor-free :class:`PersistentView` (the
``TicketLauncherView`` precedent): one static custom_id, registered once at
boot with ``bot.add_view``, so the button keeps working across restarts for
every member. Which giveaway a click belongs to is read from the clicked
message's id — the view itself holds no state.
"""

from __future__ import annotations

import logging
from datetime import datetime

import discord

from core.runtime.persistent_views import PersistentView, register
from services import giveaway_service
from services.giveaway_config import GIVEAWAY_EMOJI
from views.base import BaseView

logger = logging.getLogger("bot.views.giveaways")

GIVEAWAY_COLOR = discord.Color.from_rgb(235, 69, 158)
ENDED_COLOR = discord.Color.dark_grey()
ENTER_CUSTOM_ID = "giveaway:enter"


def _ts(when: datetime, style: str) -> str:
    return f"<t:{int(when.timestamp())}:{style}>"


def running_embed(giveaway: giveaway_service.Giveaway, entries: int) -> discord.Embed:
    """The live giveaway: prize, end time, winners, host, entry count."""
    lines = [
        f"**{giveaway.prize}**",
        "",
        f"Click **{GIVEAWAY_EMOJI} Enter** to join.",
        f"Ends {_ts(giveaway.ends_at, 'R')} ({_ts(giveaway.ends_at, 'f')})",
        f"Winners: **{giveaway.winners_count}**",
        f"Hosted by <@{giveaway.host_id}>",
    ]
    if giveaway.required_role_id:
        lines.append(f"Only members with <@&{giveaway.required_role_id}> can enter")
    lines.append(f"Entries: **{entries:,}**")
    embed = discord.Embed(
        title=f"{GIVEAWAY_EMOJI} Giveaway",
        description="\n".join(lines),
        color=GIVEAWAY_COLOR,
    )
    embed.set_footer(text=f"Giveaway #{giveaway.id}")
    return embed


def ended_embed(
    giveaway: giveaway_service.Giveaway,
    entries: int,
    winner_ids: list[int],
    *,
    rerolled: bool = False,
) -> discord.Embed:
    """The finished giveaway: who won (or that nobody could)."""
    if winner_ids:
        label = "New winner" if rerolled else "Winner"
        if len(winner_ids) > 1:
            label += "s"
        won = f"{label}: " + ", ".join(f"<@{w}>" for w in winner_ids)
    else:
        won = "No valid entries — nobody won."
    lines = [
        f"**{giveaway.prize}**",
        "",
        won,
        f"Hosted by <@{giveaway.host_id}>",
        f"Entries: **{entries:,}**",
    ]
    embed = discord.Embed(
        title=f"{GIVEAWAY_EMOJI} Giveaway ended",
        description="\n".join(lines),
        color=ENDED_COLOR,
    )
    embed.set_footer(text=f"Giveaway #{giveaway.id}")
    return embed


def cancelled_embed(giveaway: giveaway_service.Giveaway) -> discord.Embed:
    embed = discord.Embed(
        title=f"{GIVEAWAY_EMOJI} Giveaway cancelled",
        description=f"~~**{giveaway.prize}**~~\n\nThis giveaway was cancelled — nobody won.",
        color=ENDED_COLOR,
    )
    embed.set_footer(text=f"Giveaway #{giveaway.id}")
    return embed


def can_enter(member: object, giveaway: giveaway_service.Giveaway) -> bool:
    """Whether ``member`` may enter: not a bot, holds the required role."""
    if getattr(member, "bot", False):
        return False
    if giveaway.required_role_id is None:
        return True
    roles = getattr(member, "roles", None) or ()
    return any(getattr(r, "id", None) == giveaway.required_role_id for r in roles)


def _cog(interaction: discord.Interaction):  # -> ProofChannelCog | None
    client = interaction.client
    get_cog = getattr(client, "get_cog", None)
    return get_cog("ProofChannelCog") if get_cog else None


@register
class GiveawayEntryView(PersistentView):
    """The public Enter button under every running giveaway."""

    SUBSYSTEM = "proof_channel"
    PANEL_ID = "giveaway_entry"
    # Public button for every member — no Help / Back-to-hub controls.
    STANDARD_NAV = False

    @discord.ui.button(
        label="Enter",
        style=discord.ButtonStyle.primary,
        emoji=GIVEAWAY_EMOJI,
        custom_id=ENTER_CUSTOM_ID,
    )
    async def enter(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        message = interaction.message
        giveaway = (
            await giveaway_service.get_by_message(message.id) if message else None
        )
        if giveaway is None or not giveaway.running:
            await interaction.response.send_message(
                "This giveaway has ended.",
                ephemeral=True,
            )
            return
        if not can_enter(interaction.user, giveaway):
            await interaction.response.send_message(
                f"Only members with <@&{giveaway.required_role_id}> can enter this giveaway.",
                ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return
        result = await giveaway_service.enter(giveaway, interaction.user.id)
        if result == giveaway_service.CLOSED:
            await interaction.response.send_message(
                "This giveaway has ended.",
                ephemeral=True,
            )
            return
        if result == giveaway_service.ALREADY_ENTERED:
            await interaction.response.send_message(
                "You're already entered. Good luck!",
                view=LeaveGiveawayView(giveaway.id, interaction.user),
                ephemeral=True,
            )
            return
        count = await giveaway_service.entry_count(giveaway.id)
        await interaction.response.send_message(
            f"{GIVEAWAY_EMOJI} You're in! ({count:,} entries so far.)",
            ephemeral=True,
        )
        cog = _cog(interaction)
        if cog is not None:
            cog.request_giveaway_refresh(giveaway.id)


class LeaveGiveawayView(BaseView):
    """Ephemeral follow-up for a member who clicked Enter twice."""

    def __init__(self, giveaway_id: int, user: discord.abc.User) -> None:
        super().__init__(user, timeout=120)  # type: ignore[arg-type]
        self.giveaway_id = giveaway_id
        self.user_id = user.id

    @discord.ui.button(label="Leave the giveaway", style=discord.ButtonStyle.secondary)
    async def leave(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        if interaction.user.id != self.user_id:  # ephemeral, but be strict
            await interaction.response.send_message("Not your entry.", ephemeral=True)
            return
        giveaway = await giveaway_service.get(self.giveaway_id)
        if giveaway is None or not giveaway.running:
            await interaction.response.edit_message(
                content="This giveaway has ended.",
                view=None,
            )
            return
        left = await giveaway_service.leave(giveaway, self.user_id)
        await interaction.response.edit_message(
            content="You left the giveaway." if left else "You weren't entered.",
            view=None,
        )
        cog = _cog(interaction)
        if cog is not None:
            cog.request_giveaway_refresh(giveaway.id)


__all__ = [
    "ENTER_CUSTOM_ID",
    "GiveawayEntryView",
    "LeaveGiveawayView",
    "can_enter",
    "cancelled_embed",
    "ended_embed",
    "running_embed",
]

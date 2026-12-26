"""The prize panel (``!prizemenu``): buttons and modals over ``#proof`` access.

Every change goes through :class:`~cogs.proof_channel_cog.ProofChannelCog`
(``_grant_or_explain`` / ``_end_session``), which the caller passes in as
``cog`` — views never import cogs.
"""

from __future__ import annotations

from typing import Any

import discord
from discord.ext import commands

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from core.runtime.permission_checks import member_has_perms_or_owner
from services.giveaway_config import MAX_PROOF_MINUTES
from utils.helpers import _parse_member
from utils.ui_constants import ECONOMY_COLOR
from views.base import HubView


class PrizeWinnerModal(discord.ui.Modal, title="Grant Prize Access"):  # type: ignore[call-arg]
    winner_input = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="Winner (mention, ID, or name)",
        max_length=100,
    )

    def __init__(self, cog: Any):
        super().__init__()
        self.cog = cog

    async def on_submit(self, interaction: discord.Interaction):
        if not await reject_without_manage_channels(interaction):
            return
        await self._grant(interaction)

    async def _grant(
        self,
        interaction: discord.Interaction,
        *,
        minutes: int = 0,
    ) -> None:
        """Give the named winner access for *minutes*; ``0`` is until ended."""
        member = _parse_member(interaction.guild, self.winner_input.value)
        if not member:
            await interaction.response.send_message(
                "❌ Member not found.",
                ephemeral=True,
            )
            return
        ch = await self.cog.get_proof_channel(interaction.guild)
        if not ch:
            await interaction.response.send_message(
                "Channel '#proof' not found.",
                ephemeral=True,
            )
            return
        if not await safe_defer(interaction, ephemeral=True):
            return
        error = await self.cog._grant_or_explain(
            ch,
            member,
            actor_id=interaction.user.id,
            minutes=minutes,
        )
        done = (
            f"✅ {member.mention} has access to {ch.mention} "
            f"for **{minutes}** minute(s)."
            if minutes
            else f"✅ {member.mention} has been granted access to {ch.mention}!"
        )
        await safe_followup(interaction, error or done, ephemeral=True)


class TimedPrizeModal(PrizeWinnerModal, title="Timed Prize Access"):  # type: ignore[call-arg]
    """The winner and the minutes in one form.

    Discord does not let a submitted form be answered with a second one.
    """

    duration_input = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="Duration (minutes)",
        placeholder="e.g. 10",
        max_length=5,
    )

    async def on_submit(self, interaction: discord.Interaction):
        if not await reject_without_manage_channels(interaction):
            return
        raw = self.duration_input.value.strip()
        if not raw.isdecimal() or not 1 <= int(raw) <= MAX_PROOF_MINUTES:
            await interaction.response.send_message(
                f"❌ Duration must be a whole number of minutes (1–{MAX_PROOF_MINUTES}).",
                ephemeral=True,
            )
            return
        await self._grant(interaction, minutes=int(raw))


class PrizeManagerView(HubView):
    """Interactive prize channel management panel."""

    def __init__(self, ctx: commands.Context, cog: Any):
        super().__init__(ctx.author)
        self.ctx = ctx
        self.cog = cog

    async def build_embed(self) -> discord.Embed:
        ch = await self.cog.get_proof_channel(self.ctx.guild)
        embed = discord.Embed(
            title="🏆 Prize Channel Manager",
            color=ECONOMY_COLOR,
        )
        if ch:
            embed.description = f"Managing {ch.mention}"
            formatted = format_overwrites(ch.overwrites)
            embed.add_field(
                name="Current Permissions",
                value=formatted[:1000] or "Default",
                inline=False,
            )
        else:
            embed.description = "⚠️ No `#proof` channel found. Create one first."
        embed.set_footer(
            text="Use buttons below to manage prize access · "
            "a giveaway's winners get this channel.",
        )
        return embed

    @discord.ui.button(label="🏆 Grant Access", style=discord.ButtonStyle.green, row=0)
    async def btn_grant(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not await reject_without_manage_channels(interaction):
            return
        await interaction.response.send_modal(PrizeWinnerModal(self.cog))

    @discord.ui.button(
        label="⏱️ Timed Access",
        style=discord.ButtonStyle.blurple,
        row=0,
    )
    async def btn_timed(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not await reject_without_manage_channels(interaction):
            return
        await interaction.response.send_modal(TimedPrizeModal(self.cog))

    @discord.ui.button(label="🔒 End Session", style=discord.ButtonStyle.danger, row=0)
    async def btn_end(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not await reject_without_manage_channels(interaction):
            return
        ch = await self.cog.get_proof_channel(interaction.guild)
        if not ch:
            await interaction.response.send_message(
                "Channel '#proof' not found.",
                ephemeral=True,
            )
            return
        if not await safe_defer(interaction):
            return
        text = await self.cog._end_session(ch, actor_id=interaction.user.id)
        embed = await self.build_embed()
        embed.description = text
        await safe_edit(interaction, embed=embed, view=self)

    @discord.ui.button(
        label="Start a giveaway",
        emoji="🎉",
        style=discord.ButtonStyle.blurple,
        row=1,
    )
    async def btn_giveaway(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ):
        if not await reject_without_manage_channels(interaction):
            return
        from views.giveaway_builder import GiveawayModal  # it imports this module

        await interaction.response.send_modal(GiveawayModal(self.cog))

    @discord.ui.button(
        label="🔄 Refresh Status",
        style=discord.ButtonStyle.secondary,
        row=1,
    )
    async def btn_refresh(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not await reject_without_manage_channels(interaction):
            return
        await interaction.response.edit_message(
            embed=await self.build_embed(),
            view=self,
        )


def _actor_has_manage_channels(interaction: discord.Interaction) -> bool:
    """True when the interacting member holds Manage Channels.

    Defensive: a missing member / permissions object degrades to ``False``
    (deny), never raises.
    """
    return member_has_perms_or_owner(
        getattr(interaction, "user", None),
        manage_channels=True,
    )


async def reject_without_manage_channels(interaction: discord.Interaction) -> bool:
    """Re-check authority at the callback; ``False`` (already replied) if denied.

    Opening the prize panel does not authorize later button/modal callbacks
    (discord-views rule), so every mutation entry point re-verifies the actor
    still holds ``manage_channels`` before acting.
    """
    if _actor_has_manage_channels(interaction):
        return True
    await interaction.response.send_message(
        "❌ You need **Manage Channels** permission to manage prize access.",
        ephemeral=True,
    )
    return False


def format_overwrites(overwrites: dict) -> str:
    lines = []
    for target, perms in overwrites.items():
        name = (
            target.name
            if isinstance(target, discord.Role)
            else getattr(target, "display_name", "Unknown")
        )
        allow = ", ".join(
            p.replace("_", " ").title() for p, v in iter(perms) if v is True
        )
        deny = ", ".join(
            p.replace("_", " ").title() for p, v in iter(perms) if v is False
        )
        lines.append(
            f"**{name}**\nAllowed: {allow or 'None'}\nDenied: {deny or 'None'}",
        )
    return "\n\n".join(lines) or "No overwrites."


__all__ = [
    "PrizeManagerView",
    "PrizeWinnerModal",
    "TimedPrizeModal",
    "format_overwrites",
    "reject_without_manage_channels",
]

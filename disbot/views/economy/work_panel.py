"""Ephemeral work sub-panel (Job Center).

``_WorkView`` is the bare select widget; ``_WorkSubView`` extends it
with a Back button that returns to the persistent ``EconomyPanelView``.
``_JobSelect`` is the dropdown — its callback performs the actual
work transaction.

After a successful work transaction the dropdown view is replaced with
a fresh :class:`_WorkResultView` that exposes an enabled
"↩ Back to Economy" button. The previous behaviour — disabling every
child of ``_WorkSubView`` and re-rendering it — created a dead-end
result screen because the Back button was disabled along with the
dropdown.
"""

from __future__ import annotations

import asyncio
import logging

import discord

from core.runtime.interaction_helpers import (
    is_private,
    safe_defer,
    safe_edit,
    safe_followup,
)
from services import earning_service
from services.economy_helpers import (
    JOBS,
    _build_economy_embed,
    _job_pay,
)
from services.role_cutover import PAUSED, legacy_blocked, xp_envelope
from services.server_logging import post_log_embed
from utils.cooldowns import format_remaining
from utils.discord_retry import DISCORD_ERRORS
from utils.ui_constants import SUCCESS_COLOR
from views.base import BaseView
from views.navigation import BackTarget, attach_back_button, chain_back

logger = logging.getLogger(__name__)


class _WorkView(BaseView):
    """Job dropdown — ownership/timeout/error handling from BaseView (RS10)."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int,
        available: list[str],
        *,
        progress: dict[str, int] | None = None,
    ):
        super().__init__(author, timeout=60)
        self.user_id = author.id
        self.guild_id = guild_id
        self.add_item(_JobSelect(author.id, guild_id, available, self, progress or {}))


class _JobSelect(discord.ui.Select):
    def __init__(
        self,
        user_id: int,
        guild_id: int,
        available: list[str],
        view: _WorkView,
        progress: dict[str, int],
    ):
        self._user_id = user_id
        self._guild_id = guild_id
        self._work_view = view
        options = []
        for name in available:
            j = JOBS[name]
            options.append(
                discord.SelectOption(
                    label=f"{j['emoji']} {name.replace('_', ' ').title()}",
                    value=name,
                    description=f"{_job_pay(name, progress.get(name, 0))} 🪙  |  +{j['xp']} XP  |  Tier {j['tier']}",
                ),
            )
        super().__init__(
            placeholder="Choose a job to work…",
            min_values=1,
            max_values=1,
            options=options,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        job_name = self.values[0]
        uid, gid = self._user_id, self._guild_id

        guild = interaction.guild
        joined = getattr(interaction.user, "joined_at", None)

        # Defer before any I/O: this handler does 4 DB ops + 2 service
        # calls (credit, award) + a webhook post before the final edit.
        # The cumulative work blows past the 3s interaction-token window
        # on a normal day.
        if not await safe_defer(interaction):
            return

        if legacy_blocked(gid):
            intake = xp_envelope(gid, uid, joined, interaction.id, f"work:{job_name}")
            if (
                intake is None
                or guild is None
                or guild.id != gid
                or getattr(interaction.user, "joined_at", None) != joined
                or interaction.user.id != uid
            ):
                await safe_followup(interaction, PAUSED, ephemeral=True)
                return
            done = await earning_service.work(uid, gid, job_name, intake=intake)
        else:
            done = await earning_service.work(uid, gid, job_name)
        if done.unavailable:
            await safe_followup(
                interaction,
                "That job is no longer available to you. No turn was used. "
                "Go back and open Work again to see your current jobs.",
                ephemeral=True,
            )
            return
        if done.wait:
            await safe_followup(
                interaction,
                f"⏰ Still on cooldown! {format_remaining(done.wait)} left.",
                ephemeral=True,
            )
            return
        job = JOBS[job_name]

        bonus_pct = min(done.times_before, 100)
        embed = discord.Embed(
            title=f"{job['emoji']} Work Complete — {job_name.replace('_', ' ').title()}",
            description=job["desc"],
            color=SUCCESS_COLOR,
        )
        embed.add_field(name="Earned", value=f"**+{done.pay}** 🪙", inline=True)
        embed.add_field(name="XP gained", value=f"**+{done.xp}** XP", inline=True)
        embed.add_field(
            name="Job mastery",
            value=f"Shifts worked · {done.times} (+{bonus_pct}% this time)\nNext shift pays {_job_pay(job_name, done.times)} 🪙",
            inline=True,
        )
        embed.add_field(
            name="Level",
            value=f"**{done.level}**{'  🎉 Level up!' if done.leveled_up else ''}",
            inline=True,
        )
        embed.set_footer(text="Come back in 1 hour to work again!")

        # Replace the dropdown view with a fresh result view so the
        # ↩ Back to Economy button stays enabled. The previous flow
        # disabled every child on ``_work_view`` (including Back),
        # leaving the user on a dead-end result screen.
        result_view = _WorkResultView(
            interaction.user,
            back_target=getattr(self._work_view, "_back_target", None),
        )
        # A lost or cancelled edit can leave the result visible. Keep Back
        # usable on an unchanged picker but never let its timeout edit over it.
        self._work_view.message = None
        try:
            edited = await safe_edit(interaction, embed=embed, view=result_view)
        except (*DISCORD_ERRORS, OSError):
            edited = False
        if edited:
            result_view.message = interaction.message
            self._work_view.stop()
        else:
            # The payment committed. A lost edit reply may hide a successful
            # update. Send only a private receipt, never another job picker.
            try:
                receipt = await safe_followup(
                    interaction,
                    "Your shift was paid. I couldn't confirm the panel update. "
                    "This receipt is for the same shift.",
                    embed=embed,
                    ephemeral=True,
                )
            except (*DISCORD_ERRORS, OSError):
                receipt = None
            if receipt is None:
                logger.warning("Work receipt delivery unconfirmed after payment")

        log_embed = discord.Embed(
            title="💼 Work Completed",
            description=(
                f"{interaction.user.mention} worked as "
                f"**{job['emoji']} {job_name.replace('_', ' ').title()}**\n"
                f"Earned **+{done.pay}** 🪙 and **+{done.xp}** XP"
            ),
            color=SUCCESS_COLOR,
        )
        try:
            await post_log_embed(interaction.client, gid, log_embed)
        except (*DISCORD_ERRORS, OSError):
            logger.warning("Work staff delivery unconfirmed after payment")

        # Both entry points submit here. Payment, receipt and staff delivery
        # are independent of this one post-commit check. No second announcement.
        if (
            done.leveled_up
            and not legacy_blocked(gid)
            and guild is not None
            and interaction.user.id == uid
        ):
            try:
                from services.xp_role_sync import sync_level_roles

                await asyncio.wait_for(
                    sync_level_roles(
                        gid,
                        uid,
                        guild,
                        done.level,
                        client=interaction.client,
                        joined=joined,
                        work=True,
                        previous_level=done.previous_level,
                    ),
                    timeout=10,
                )
            except Exception:
                logger.warning(
                    "Work XP role check incomplete for guild %d", gid, exc_info=True
                )


class _WorkSubView(_WorkView):
    """Work sub-panel with a Back button to return to the economy hub."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int,
        available: list[str],
        back_target: BackTarget | None = None,
        *,
        progress: dict[str, int] | None = None,
    ):
        super().__init__(author, guild_id, available, progress=progress)
        # AB2: propagate the hub's back chain (e.g. back-to-Help when opened via
        # !economymenu) so "↩ Back" rebuilds Economy with the chain re-attached.
        self._back_target = back_target

        async def _build_parent(
            interaction: discord.Interaction,
        ) -> tuple[discord.Embed, discord.ui.View]:
            # Late import — main_panel imports from this module.
            from views.economy.main_panel import EconomyPanelView

            embed = await _build_economy_embed(
                interaction.user,
                interaction.guild_id,
                private=is_private(interaction.message),
            )
            return embed, EconomyPanelView()

        attach_back_button(
            self,
            label="↩ Back",
            custom_id="economy:work:back",
            parent_builder=chain_back(_build_parent, back_target),
            row=1,
        )


class _WorkResultView(BaseView):
    """Result screen shown after a successful work transaction.

    Single Back-to-Economy button — replaces the previous pattern of
    disabling every child on ``_WorkSubView`` (which silently disabled
    Back and left the user with no escape). Ownership/timeout/error
    handling come from BaseView (RS10).
    """

    def __init__(
        self,
        author: discord.Member | discord.User,
        back_target: BackTarget | None = None,
    ):
        super().__init__(author, timeout=60)
        self._back_target = back_target

        async def _build_parent(
            interaction: discord.Interaction,
        ) -> tuple[discord.Embed, discord.ui.View]:
            # Late import — main_panel imports from this module.
            from views.economy.main_panel import EconomyPanelView

            embed = await _build_economy_embed(
                interaction.user,
                interaction.guild_id,
                private=is_private(interaction.message),
            )
            return embed, EconomyPanelView()

        attach_back_button(
            self,
            label="↩ Back to Economy",
            custom_id="economy:back",
            parent_builder=chain_back(_build_parent, back_target),
            row=0,
        )

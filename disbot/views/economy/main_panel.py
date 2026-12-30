"""EconomyPanelView — the persistent economy hub.

PersistentView with SUBSYSTEM="economy"; six action buttons that
route through ``services`` for every balance
mutation.  Sub-views (work, shop) are spawned via local imports
inside the button callbacks to keep the import graph acyclic.

Also exports :func:`attach_back_to_economy_button`, mirroring the
sibling helpers
:func:`disbot.cogs.help_cog._attach_back_to_help_button`,
:func:`disbot.cogs.admin_cog.attach_back_to_admin_button`,
:func:`disbot.views.settings.subsystem_view.attach_back_to_settings_button`,
and :func:`disbot.views.games.hub.attach_back_to_games_button`.
"""

from __future__ import annotations

import logging

import discord

from core.runtime import usage
from core.runtime.interaction_helpers import (
    is_private,
    safe_defer,
    safe_edit,
    safe_followup,
)
from core.runtime.persistent_views import PersistentView, register
from services import earning_service
from services.economy_helpers import (
    _WORK_COOLDOWN,
    JOBS,
    _available_jobs,
    _build_economy_embed,
    _job_pay,
    _job_unlocked,
    _shop_embed,
)
from services.server_logging import post_log_embed
from utils import db
from utils.cooldowns import check_cooldown, format_remaining
from utils.db.economy import job_progress
from utils.discord_retry import DISCORD_ERRORS
from utils.ui_constants import ECONOMY_COLOR, INFO_COLOR
from views.navigation import BackTarget, attach_back_button, chain_back

logger = logging.getLogger(__name__)


async def jobs_panel(interaction: discord.Interaction) -> tuple[discord.Embed, None]:
    """Job availability reveals both level and owned items."""
    uid, gid = interaction.user.id, interaction.guild_id
    xp_row = await db.get_xp(uid, gid)
    level = xp_row["level"]
    inv = await db.get_inventory(uid, gid)

    embed = discord.Embed(title="📋 All Jobs", color=INFO_COLOR)
    tiers: dict[int, list[str]] = {}
    for name, data in JOBS.items():
        tiers.setdefault(data["tier"], []).append(name)

    progress = await job_progress(uid, gid)
    for tier_num in sorted(tiers):
        lines = []
        for name in tiers[tier_num]:
            data = JOBS[name]
            times = progress.get(name, 0)
            pay = _job_pay(name, times)
            unlocked = _job_unlocked(data, level, inv)
            lock_str = "✅" if unlocked else "🔒"
            req_parts = []
            if data["level"]:
                req_parts.append(f"Lv{data['level']}")
            if data["items"]:
                req_parts.append(", ".join(data["items"]))
            req = f" *(req: {', '.join(req_parts)})*" if req_parts else ""
            mastery = f" | mastery {min(times, 100)}/100" if times else ""
            lines.append(
                f"{lock_str} {data['emoji']} **{name.replace('_', ' ').title()}** "
                f"— {pay} 🪙 / work{req}{mastery}",
            )
        embed.add_field(
            name=f"Tier {tier_num}",
            value="\n".join(lines),
            inline=False,
        )
    embed.set_footer(
        text=f"Your level: {level}  |  Pay shown includes mastery bonus.",
    )
    return embed, None


async def work_panel(
    interaction: discord.Interaction, *, back: BackTarget | None = None
):
    from views.economy.work_panel import _WorkSubView

    uid, gid = interaction.user.id, interaction.guild_id
    row = await db.ensure_and_get_economy(uid, gid)
    on_cd, secs = check_cooldown(row["last_worked"], _WORK_COOLDOWN)
    if on_cd:
        return discord.Embed(
            description=f"Rest for **{format_remaining(secs)}** before working again."
        ), None
    available = await _available_jobs(uid, gid)
    if not available:
        return discord.Embed(
            description="No jobs available. Earn XP or buy required items from `!shop`."
        ), None
    embed = discord.Embed(
        title="Job Center",
        description="Choose a job below. Pay includes mastery. Each shift adds 1% of base pay for next time, up to 100%. Coins round down.",
        color=INFO_COLOR,
    )
    return embed, _WorkSubView(
        interaction.user,
        gid,
        available,
        back_target=back,
        progress=await job_progress(uid, gid),
    )


async def _personal_panel(
    interaction: discord.Interaction, embed: discord.Embed, view: discord.ui.View
) -> bool:
    """Keep member details off shared hubs and report confirmed delivery."""
    if is_private(interaction.message):
        return await safe_edit(
            interaction, replace_panel=True, attachments=[], embed=embed, view=view
        )
    if isinstance(view, PersistentView):
        # A receipt needs no second copy of the shared hub.
        sent = await safe_followup(interaction, embed=embed, ephemeral=True)
    else:
        sent = await safe_followup(interaction, embed=embed, view=view, ephemeral=True)
        if sent is not None and hasattr(view, "message"):
            view.message = sent  # type: ignore[attr-defined]
    return sent is not None


@register
class EconomyPanelView(PersistentView):
    """Persistent, stateless economy control panel hub.

    All callbacks derive user context from ``interaction`` — no ``ctx`` stored.
    Ownership is enforced by PersistentView.interaction_check via anchor lookup.
    """

    SUBSYSTEM = "economy"

    def __init__(self) -> None:
        super().__init__()
        # The bag moved to the character; !inventory still opens it.
        self.remove_item(self.inventory_btn)

    @classmethod
    def for_old_message(cls) -> EconomyPanelView:
        view = cls()
        view.add_item(view.inventory_btn)
        return view

    @discord.ui.button(
        label="🎁 Daily",
        style=discord.ButtonStyle.green,
        custom_id="economy:daily",
        row=0,
    )
    async def daily_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        # Defer first — DB reads + writes below would otherwise risk
        # exceeding the 3-second interaction window.
        if not await safe_defer(interaction):
            return

        uid, gid = interaction.user.id, interaction.guild_id
        claim = await earning_service.claim_daily(uid, gid)
        if claim.wait:
            await safe_followup(
                interaction,
                f"⏰ Already claimed today! Come back in **{format_remaining(claim.wait)}**.",
                ephemeral=True,
            )
            return

        embed = discord.Embed(
            title="🎁 Daily Reward",
            description=f"{claim.emoji} **{claim.tier}** reward!",
            color=ECONOMY_COLOR,
        )
        embed.set_author(
            name=interaction.user.display_name,
            icon_url=interaction.user.display_avatar.url,
        )
        embed.add_field(
            name="Coins earned", value=f"**+{claim.amount}** 🪙", inline=True
        )
        embed.add_field(
            name="Streak",
            value=f"🔥 **{claim.streak}** day{'' if claim.streak == 1 else 's'}",
            inline=True,
        )
        private = is_private(interaction.message)
        if private:
            embed.set_footer(text="Click ↩ Overview to return.")
        try:
            delivered = await _personal_panel(interaction, embed, self)
        except (*DISCORD_ERRORS, OSError):
            delivered = False
        # The claim committed. Only a failed private edit gets a fallback.
        # A shared panel already attempted its one private receipt.
        if private and not delivered:
            try:
                sent = await safe_followup(
                    interaction,
                    "Your daily reward was paid. This receipt is for the same claim.",
                    embed=embed.copy().remove_footer(),
                    ephemeral=True,
                )
                delivered = sent is not None
            except (*DISCORD_ERRORS, OSError):
                delivered = False
        if not delivered:
            logger.warning("Daily receipt delivery unconfirmed after payment")

        log_embed = discord.Embed(
            title="🎁 Daily Claimed",
            description=(
                f"{interaction.user.mention} claimed **{claim.emoji} {claim.tier}** "
                f"— **+{claim.amount}** 🪙"
            ),
            color=ECONOMY_COLOR,
        )
        await post_log_embed(interaction.client, gid, log_embed)

    @discord.ui.button(
        label="💼 Work",
        style=discord.ButtonStyle.blurple,
        custom_id="economy:work",
        row=0,
    )
    async def work_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        if interaction.response.is_done() or not await safe_defer(interaction):
            return
        embed, view = await work_panel(
            interaction, back=getattr(self, "_back_target", None)
        )
        if view is None:
            await safe_followup(interaction, embed=embed, ephemeral=True)
            return
        await _personal_panel(interaction, embed, view)

    @discord.ui.button(
        label="🛒 Shop",
        style=discord.ButtonStyle.blurple,
        custom_id="economy:shop",
        row=0,
    )
    async def shop_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        with usage.direct(interaction, "economy.shop"):
            from views.economy.shop_panel import _ShopSubView

            gid = interaction.guild_id
            shop_view = _ShopSubView(interaction.user, gid)
            # AB2: propagate this panel's back target (e.g. back-to-Help)
            # so the shop's Back button rebuilds Economy with the chain
            # re-attached.
            shop_view._back_target = getattr(self, "_back_target", None)
            if is_private(interaction.message):
                await interaction.response.edit_message(
                    embed=_shop_embed(), view=shop_view
                )
            else:
                await _personal_panel(interaction, _shop_embed(), shop_view)

    @discord.ui.button(
        label="💰 Balance",
        style=discord.ButtonStyle.grey,
        custom_id="economy:balance",
        row=1,
    )
    async def balance_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        if interaction.response.is_done() or not await safe_defer(interaction):
            return
        uid, gid = interaction.user.id, interaction.guild_id
        coins = await db.get_coins(uid, gid)
        xp_row = await db.get_xp(uid, gid)
        embed = discord.Embed(
            title=f"💰 {interaction.user.display_name}'s Wallet",
            color=ECONOMY_COLOR,
        )
        embed.set_thumbnail(url=interaction.user.display_avatar.url)
        embed.add_field(name="🪙 Coins", value=f"**{coins:,}**", inline=True)
        embed.add_field(name="🏆 Level", value=str(xp_row["level"]), inline=True)
        await _personal_panel(interaction, embed, self)

    @discord.ui.button(
        label="🎒 Inventory",
        style=discord.ButtonStyle.grey,
        custom_id="economy:inventory",
        row=1,
    )
    async def inventory_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ):
        with usage.direct(interaction, "economy.inventory") as observed:
            from cogs.inventory_cog import (
                UnifiedInventoryView,
                _build_combined_inventory,
            )

            if interaction.response.is_done() or not await safe_defer(interaction):
                observed.outcome = "error"
                return

            uid, gid = interaction.user.id, interaction.guild_id
            grouped = await _build_combined_inventory(uid, gid)
            view = UnifiedInventoryView(interaction.user, interaction.user, grouped)
            # AB2: forward this panel's own back target (back-to-Help if
            # opened via /help economy) so back-to-Economy from Inventory
            # rebuilds Economy WITH back-to-Help re-attached.
            attach_back_to_economy_button(
                view,
                interaction.user,
                grandparent=getattr(self, "_back_target", None),
            )
            await _personal_panel(interaction, view.build_hub_embed(), view)

    @discord.ui.button(
        label="📋 Jobs",
        style=discord.ButtonStyle.grey,
        custom_id="economy:jobs",
        row=1,
    )
    async def jobs_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        if interaction.response.is_done() or not await safe_defer(interaction):
            return
        embed, _ = await jobs_panel(interaction)
        await _personal_panel(interaction, embed, self)

    @discord.ui.button(
        label="🏛️ Treasury",
        style=discord.ButtonStyle.grey,
        custom_id="economy:treasury",
        row=1,
    )
    async def treasury_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ):
        # views→views (clean): the treasury panel opener lives in the view layer.
        with usage.direct(interaction, "economy.treasury") as observed:
            from views.treasury import open_treasury_panel

            if interaction.response.is_done() or not await safe_defer(interaction):
                observed.outcome = "error"
                return
            embed, view = await open_treasury_panel(
                interaction.user, interaction.guild_id
            )
            # The treasury brings its own buttons back to Economy and Help.
            await _personal_panel(interaction, embed, view)

    @discord.ui.button(
        label="↩ Overview",
        style=discord.ButtonStyle.secondary,
        custom_id="economy:overview",
        row=2,
    )
    async def overview_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ):
        with usage.direct(interaction, "economy.overview"):
            embed = await _build_economy_embed(
                interaction.user,
                interaction.guild_id,
                private=is_private(interaction.message),
            )
            await interaction.response.edit_message(embed=embed, view=self)


def attach_back_to_economy_button(
    view: discord.ui.View,
    author: discord.Member | discord.User,
    *,
    grandparent: BackTarget | None = None,
) -> bool:
    """Append a "↩ Back to Economy" control to a child view opened from the hub.

    Thin wrapper around :func:`views.navigation.attach_back_button`. The
    parent-builder closure rebuilds a fresh :class:`EconomyPanelView` on
    click so the persistent hub reflects current state, not a snapshot.

    AB2: when ``grandparent`` is supplied (typically Help's own
    :class:`BackTarget`), :func:`views.navigation.chain_back` wraps the
    builder so the rebuilt Economy panel also gets the grandparent
    re-attached. This is how Help → Economy → Inventory → Back
    preserves back-to-Help on the rebuilt Economy.

    Also stashes ``view._back_target`` for further-down openers (e.g.
    a Category view inside Inventory) to chain back through Economy.

    Returns ``False`` (no-op) if the view is already at Discord's 25-component
    cap — ``attach_back_button`` logs a WARNING in that case so operators can
    see why a panel lost its back nav.
    """

    async def _build_economy_parent(
        interaction: discord.Interaction,
    ) -> tuple[discord.Embed, discord.ui.View]:
        embed = await _build_economy_embed(
            author, interaction.guild_id, private=is_private(interaction.message)
        )
        return embed, EconomyPanelView()

    composed_builder = chain_back(_build_economy_parent, grandparent)
    added = attach_back_button(
        view,
        label="↩ Back to Economy",
        custom_id="economy:back",
        parent_builder=composed_builder,
        row=4,
        style=discord.ButtonStyle.secondary,
        error_message="Could not reload the Economy hub. Please try again.",
    )
    view._back_target = BackTarget(  # type: ignore[attr-defined]
        builder=composed_builder,
        label="↩ Back to Economy",
        custom_id="economy:back",
    )
    return added


__all__ = ["EconomyPanelView", "attach_back_to_economy_button"]

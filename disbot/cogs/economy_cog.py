"""Economy subsystem — thin command dispatcher.

Persistent panel + ephemeral sub-views live under ``views.economy``.
Shared constants and helper functions (JOBS, SHOP_ITEMS, _pick_daily,
_build_economy_embed, …) live under ``cogs.economy._helpers``.

This file hosts only:
  - the EconomyCog class with its prefix commands
  - the economy-log channel lifecycle (on_ready / on_guild_join)
  - re-exports of every previously module-level public name so
    historical imports from ``cogs.economy_cog`` keep resolving.
"""

from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from core.runtime import guild_resources, panel_manager, resources
from core.runtime.interaction_helpers import is_private, safe_defer, safe_followup
from core.runtime.permission_checks import admin_or_owner
from services import earning_service, economy_service
from services.economy_helpers import (
    _DAILY_TIERS,
    _build_economy_embed,
    _daily_weights,
    _shop_embed,
)
from services.server_logging import post_log_embed
from utils import db
from utils.cooldowns import format_remaining
from utils.ui_constants import ECONOMY_COLOR

# Views — importing this module triggers the @register decorator on
# EconomyPanelView, which adds it to persistent_views._REGISTRY so
# restoration on bot restart can re-attach the view.  Only the names
# this cog actually uses are imported here as of S5.2 — the unused
# back-compat re-exports of _JobSelect / _ShopPanelSelect / _ShopSelect
# / _ShopSubView / _WorkSubView have been dropped (no consumers).
from views.economy import EconomyPanelView, _ShopView

logger = logging.getLogger("bot")


class EconomyCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self) -> None:
        from cogs.economy.schemas import register_schemas

        register_schemas()

    @commands.cooldown(rate=3, per=10, type=commands.BucketType.user)
    @commands.command(
        name="economymenu",
        aliases=["economy"],
        # The slash is /economy; the typed twin is advertised too (2026-12-20).
        extras={"alias_classification": "power_user_shortcut"},
    )
    async def economy_menu(self, ctx: commands.Context):
        """Open the interactive economy control panel."""
        view = EconomyPanelView()
        embed = await _build_economy_embed(ctx.author, ctx.guild.id)
        await panel_manager.get_or_render_panel(ctx, "economy", embed, view)

    async def build_help_menu_view(
        self,
        interaction: discord.Interaction,
        *,
        private: bool = False,
    ) -> tuple[discord.Embed, discord.ui.View]:
        """Help-menu direct-navigation hook (returns the economy hub panel)."""
        view = EconomyPanelView()
        embed = await _build_economy_embed(
            interaction.user,
            interaction.guild_id,
            private=private or is_private(getattr(interaction, "message", None)),
        )
        return embed, view

    @app_commands.command(
        name="economy",
        description="Open the Economy hub (daily, work, shop, balance).",
    )
    async def economy_slash(self, interaction: discord.Interaction) -> None:
        """Slash front door for the Economy hub — ephemeral.

        PR E1 — user-tier slash. Reuses
        :meth:`build_help_menu_view` so the slash entry uses the same
        panel + embed builder as the help-routed entry. Response is
        ephemeral (per the ``/help`` convention).
        """
        if not await safe_defer(interaction, ephemeral=True):
            return
        embed, view = await self.build_help_menu_view(interaction, private=True)
        await safe_followup(interaction, embed=embed, view=view, ephemeral=True)

    # ------------------------------------------------------------------ events

    @commands.Cog.listener()
    async def on_ready(self):
        """Pick up an existing #economy-log in servers that never chose one."""
        for guild in self.bot.guilds:
            try:
                await self._adopt_log_channel(guild)
            except Exception:
                logger.warning("Skipped economy log setup in guild %d", guild.id)

    @commands.Cog.listener()
    async def on_guild_join(self, guild: discord.Guild):
        """Pick up an #economy-log the server already has (never makes one)."""
        await self._adopt_log_channel(guild)

    async def _record_log_channel(
        self,
        guild: discord.Guild,
        channel_id: str,
        *,
        actor: discord.Member | discord.User | None,
        actor_type: str = "user",
    ) -> None:
        """Persist the economy log channel via :class:`BindingMutationPipeline`.

        P0-3 arc PR 2 retired the ``economy_log_channel`` scalar
        ``SettingSpec``; the log channel now lives in the binding lane
        (``economy.log_channel``) so there is one canonical pointer owner.
        Used by both the system-triggered ``_adopt_log_channel`` path
        (``on_ready`` / ``on_guild_join``, ``actor_type='system'``,
        ``actor=None``) and the admin ``!setlogchannel`` command
        (``actor_type='user'``, ``actor`` is the invoking member).  The
        pipeline records the change in ``binding_audit_log`` (a system
        write records the bot's own id as actor_id, since that column is
        NOT NULL — ``actor_type`` is the real discriminator).
        """
        from core.runtime.subsystem_schema import BindingKind
        from services.binding_mutation import BindingMutationPipeline

        await BindingMutationPipeline().set_binding(
            guild,
            "economy",
            "log_channel",
            BindingKind.CHANNEL,
            int(channel_id),
            actor,
            actor_type=actor_type,
            only_if_absent=actor_type == "system",
        )

    async def _adopt_log_channel(self, guild: discord.Guild) -> None:
        """Use a channel named #economy-log as the log when none is set.

        It used to *make* that channel, public and unasked, in every server the
        bot joined, and again after each restart when an owner had deleted it
        (live test 2026-12-22). Without one, level-ups are announced in the chat
        they happen in; owners add a log with ``!setlogchannel`` or Settings.
        """
        from core.runtime.config_arbitration import get_economy_log_channel
        from services import server_logging
        from services.binding_mutation import BindingAlreadyChosenError
        from services.setup_capabilities import Action, assess

        configured = await get_economy_log_channel(guild.id)
        if configured.value is not None:
            channel = guild.get_channel(configured.value)
            if (
                not isinstance(channel, discord.TextChannel)
                or not assess(
                    Action.PRIVATE_LOG,
                    guild,
                    channel=channel,
                    staff_roles=await server_logging.log_staff_roles(guild),
                ).available
            ):
                logger.warning(
                    "Economy log unavailable in guild %d. Choose a private staff "
                    "channel with !setlogchannel.",
                    guild.id,
                )
            return

        existing = resources.resolve_channel(guild, name="economy-log")
        if not isinstance(existing, discord.TextChannel):
            return
        staff = await server_logging.log_staff_roles(guild)
        if not await server_logging.economy_log_unbound(guild):
            return
        if (
            guild.get_channel(existing.id) is not existing
            or sum(ch.name == "economy-log" for ch in guild.text_channels) != 1
            or not assess(
                Action.PRIVATE_LOG, guild, channel=existing, staff_roles=staff
            ).available
        ):
            logger.warning(
                "Skipped automatic economy log in guild %d. Choose one private "
                "staff channel with !setlogchannel.",
                guild.id,
            )
            return
        try:
            await self._record_log_channel(
                guild, str(existing.id), actor=None, actor_type="system"
            )
        except BindingAlreadyChosenError:
            # A concurrent admin choice or another listener won the insert.
            return

    # ------------------------------------------------------------------ !daily

    @commands.cooldown(rate=2, per=5, type=commands.BucketType.user)
    @commands.command(name="daily")
    async def daily(self, ctx: commands.Context):
        """Claim your daily reward. Higher streaks unlock better odds!"""
        uid, gid = ctx.author.id, ctx.guild.id
        claim = await earning_service.claim_daily(uid, gid)
        if claim.wait:
            await ctx.send(
                f"⏰ Already claimed today! Come back in **{format_remaining(claim.wait)}**.",
                delete_after=10,
            )
            return

        weights = _daily_weights(claim.streak)
        chance_preview = " · ".join(
            f"{t[0]}: {w:.1f}%" for t, w in zip(_DAILY_TIERS, weights, strict=True)
        )

        embed = discord.Embed(
            title="🎁 Daily Reward",
            description=f"{claim.emoji} **{claim.tier}** reward!",
            color=ECONOMY_COLOR,
        )
        embed.set_author(
            name=ctx.author.display_name,
            icon_url=ctx.author.display_avatar.url,
        )
        embed.add_field(
            name="Coins earned", value=f"**+{claim.amount}** 🪙", inline=True
        )
        embed.add_field(
            name="Streak",
            value=f"🔥 **{claim.streak}** day{'' if claim.streak == 1 else 's'}",
            inline=True,
        )
        embed.add_field(name="Total claims", value=str(claim.claims), inline=True)
        embed.set_footer(text=f"Current odds → {chance_preview}")
        await ctx.send(embed=embed)

        log_embed = discord.Embed(
            title="🎁 Daily Claimed",
            description=(
                f"{ctx.author.mention} claimed **{claim.emoji} {claim.tier}** "
                f"— **+{claim.amount}** 🪙"
            ),
            color=ECONOMY_COLOR,
        )
        await post_log_embed(self.bot, gid, log_embed)

    # ------------------------------------------------------------------ !work

    @commands.cooldown(rate=2, per=5, type=commands.BucketType.user)
    @commands.command(name="work")
    async def work(self, ctx: commands.Context):
        """Open the job selector and earn coins + XP (1 h cooldown)."""
        from views.economy.main_panel import work_panel
        from views.private_panel import send_game_panel

        await send_game_panel(ctx, work_panel)

    # ------------------------------------------------------------------ !shop

    @commands.command(name="shop")
    async def shop(self, ctx: commands.Context):
        """Browse and buy items from the shop."""
        view = _ShopView(ctx.author, ctx.guild.id)
        msg = await ctx.send(embed=_shop_embed(), view=view)
        view.message = msg

    # ------------------------------------------------------------------ !balance

    @commands.command(name="balance", aliases=["bal", "wallet"])
    async def balance(self, ctx: commands.Context, member: discord.Member = None):
        """Show your (or another user's) current coin balance."""
        from services.member_menu import shares_wallet
        from views.private_panel import send_game_panel

        target = member or ctx.author

        async def wallet(
            interaction: discord.Interaction,
        ) -> tuple[discord.Embed, None]:
            guild_id = interaction.guild_id or 0
            other = target.id != interaction.user.id
            guild = interaction.guild
            if other and (
                guild is None
                or guild_resources.resolve_member(guild, target.id) is None
                or not await shares_wallet(target.id, guild_id)
            ):
                return discord.Embed(description="This wallet is private."), None
            coins = await db.get_coins(target.id, guild_id)
            # A private launcher can outlive membership or a sharing choice.
            if other and (
                guild is None
                or not await shares_wallet(target.id, guild_id)
                or guild_resources.resolve_member(guild, target.id) is None
            ):
                return discord.Embed(description="This wallet is private."), None
            embed = discord.Embed(
                title=f"💰 {target.display_name}'s Wallet", color=ECONOMY_COLOR
            )
            embed.add_field(name="🪙 Coins", value=f"**{coins:,}**", inline=True)
            embed.set_footer(
                text="Manage wallet lookups under My SuperBot → Privacy & Data."
            )
            return embed, None

        if target.id != ctx.author.id:
            from views.private_panel import launch_private

            await launch_private(ctx, wallet, permission="member")
            return
        await send_game_panel(ctx, wallet)

    # ------------------------------------------------------------------ !pay

    @commands.cooldown(rate=3, per=10, type=commands.BucketType.user)
    @commands.command(name="pay", aliases=["transfer"])
    async def pay(
        self,
        ctx: commands.Context,
        member: discord.Member = None,
        amount: int = None,
    ):
        """Send coins to another member. Usage: !pay @user <amount>"""
        if member is None or amount is None:
            await ctx.send("Usage: `!pay @user <amount>`", delete_after=10)
            return
        if member.bot:
            await ctx.send("❌ You can't pay a bot.", delete_after=10)
            return
        if member.id == ctx.author.id:
            await ctx.send("❌ You can't pay yourself.", delete_after=10)
            return
        if amount <= 0:
            await ctx.send("❌ Amount must be positive.", delete_after=10)
            return
        gid = ctx.guild.id
        try:
            await economy_service.transfer(
                gid,
                ctx.author.id,
                member.id,
                amount,
                reason="gift",
                actor_id=ctx.author.id,
            )
        except economy_service.InsufficientFundsError:
            await ctx.send(
                "Not enough coins. Use !balance to show your wallet here or /help for a private menu.",
                delete_after=10,
            )
            return

        embed = discord.Embed(
            title="💸 Payment sent",
            description=f"{ctx.author.mention} → {member.mention}",
            color=ECONOMY_COLOR,
        )
        embed.set_author(
            name=ctx.author.display_name,
            icon_url=ctx.author.display_avatar.url,
        )
        embed.add_field(name="Amount", value=f"**{amount:,}** 🪙", inline=True)
        await ctx.send(embed=embed)

        log_embed = discord.Embed(
            title="💸 Coins transferred",
            description=(
                f"{ctx.author.mention} paid {member.mention} **{amount:,}** 🪙"
            ),
            color=ECONOMY_COLOR,
        )
        await post_log_embed(self.bot, gid, log_embed)

    # ------------------------------------------------------------------ !setlogchannel

    @commands.command(name="setlogchannel")
    @admin_or_owner()
    async def setlogchannel(self, ctx: commands.Context, channel: discord.TextChannel):
        """Set the economy log channel. Usage: !setlogchannel #channel"""
        from services import channel_slots

        try:
            await channel_slots.choose(
                ctx.guild, "economy", "log_channel", channel.id, ctx.author
            )
        except channel_slots.ChannelSlotError as exc:
            await ctx.send(f"Economy log unchanged. {exc.words}")
            return
        await ctx.send(
            f"✅ Staff in {channel.mention} can see earnings, purchases and transfers."
        )

    # ------------------------------------------------------------------ !joblist

    @commands.command(name="joblist", aliases=["jobs"])
    async def joblist(self, ctx: commands.Context):
        """Show all jobs, requirements, and your mastery for each."""
        from views.economy.main_panel import jobs_panel
        from views.private_panel import send_game_panel

        await send_game_panel(ctx, jobs_panel)


async def setup(bot: commands.Bot):
    await bot.add_cog(EconomyCog(bot))

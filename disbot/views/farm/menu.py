"""The farm menu — the interactive idle-farm hub panels.

Two author-restricted :class:`HubView` panels (mirrors the mining hub →
workshop-sub-hub split, ``views/mining/main_panel.py``):

* **FarmMenuView** — the main loop: **🥚 Collect** settled eggs for coins + game
  XP · **🛒 Shop** opens the shop sub-view · **🔄 Refresh** re-settles & redraws.
* **FarmShopView** — the coin sinks: **🐔 Buy hen** (faster lay rate) · **🏠
  Upgrade coop** (bigger egg cap) · **◀ Back** to the main panel.

Reached from ``!farm``, the Help hub (``FarmCog.build_help_menu_view``), and the
Explore world hub. Each action re-reads the live state and redraws in place.
"""

from __future__ import annotations

import time

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit
from services import farm_workflow
from utils import db, idle_summary
from utils import farm as farm_mod
from utils.ui_constants import GAME_COLOR
from views.base import HubView
from views.navigation import carry_back

#: The capped nudge for the farm's "while you were away" blurb.
_COOP_FULL_NOTE = "The coop is full."


def build_farm_embed(
    state: farm_mod.FarmState,
    balance: int,
    *,
    seconds_to_full: int = 0,
    away_summary: str | None = None,
) -> discord.Embed:
    """The main farm-panel embed — flock, coop fill, lay rate, and balance.

    *away_summary* (the optional "while you were away" blurb) renders as the first
    field when something accrued since the player's last action.
    """
    capacity = farm_mod.coop_capacity(state.coop_level, state.chickens)
    rate = farm_mod.lay_rate_per_hour(state.chickens)
    full = state.eggs >= capacity
    if full:
        step = "🥚 Collect your eggs, the coop is full."
    elif state.eggs > 0:
        step = "🥚 Collect your eggs, or let the coop fill up first."
    else:
        step = "Wait for eggs. More hens (🛒 Shop) lay faster."
    until = "" if full else f", full in {idle_summary.format_duration(seconds_to_full)}"
    lines = [away_summary, ""] if away_summary else []
    lines += [
        f"**Next:** {step}",
        "",
        farm_mod.egg_bar(state.eggs, capacity),
        f"🪙 Worth **{farm_mod.collect_value(state.eggs)}**{until}",
        f"🐔 **{state.chickens}** {'hen' if state.chickens == 1 else 'hens'}, "
        f"{rate} eggs an hour",
        f"🏠 Coop level **{state.coop_level}**, holds "
        f"{farm_mod.coop_hours(state.coop_level)} hours of eggs",
    ]
    embed = discord.Embed(
        title="🐔 Chicken farm",
        description="\n".join(lines),
        color=GAME_COLOR,
    )
    embed.set_footer(text=f"You have {balance} 🪙")
    return embed


def _offer(
    price: int,
    state: farm_mod.FarmState,
    *,
    chickens: int | None = None,
    coop_level: int | None = None,
) -> str:
    """The price, what it adds in a day, and when it is earned back."""
    more = farm_mod.coins_a_day(
        chickens or state.chickens,
        coop_level or state.coop_level,
    ) - farm_mod.coins_a_day(state.chickens, state.coop_level)
    days = farm_mod.days_to_earn_back(price, more)
    if days is None:
        # At this many visits the coop never fills up, so more room gives time.
        hours = farm_mod.coop_hours(coop_level or state.coop_level)
        return f"**{price:,}** 🪙, lets you stay away for {hours} hours"
    return (
        f"**{price:,}** 🪙, gives about **{more:,}** 🪙 more a day\n"
        f"Earned back in {days} {'day' if days == 1 else 'days'} "
        f"if you collect {farm_mod.VISITS_A_DAY} times a day"
    )


def build_shop_embed(
    state: farm_mod.FarmState | None = None,
    balance: int | None = None,
) -> discord.Embed:
    """The shop sub-panel embed.

    Opening and buying both use live state so the next prices are visible.
    """
    embed = discord.Embed(
        title="🛒 Farm Shop",
        description=(
            "**🐔 Buy hen**: more eggs every time you collect.\n"
            "**🏠 Upgrade coop**: an hour more of eggs, so you can stay away longer.\n"
            "✨ One egg in a hundred is golden."
        ),
        color=GAME_COLOR,
    )
    if state is not None:
        if farm_mod.can_buy_chicken(state.chickens):
            hen = _offer(
                farm_mod.chicken_price(state.chickens),
                state,
                chickens=state.chickens + 1,
            )
        else:
            hen = "maxed"
        if farm_mod.can_upgrade_coop(state.coop_level):
            coop = _offer(
                farm_mod.coop_upgrade_price(state.coop_level),
                state,
                coop_level=state.coop_level + 1,
            )
        else:
            coop = "maxed"
        embed.add_field(
            name=f"🐔 Next hen (you have {state.chickens})",
            value=hen,
            inline=False,
        )
        embed.add_field(
            name=f"🏠 Next coop (level {state.coop_level} now)",
            value=coop,
            inline=False,
        )
    if balance is not None:
        embed.set_footer(text=f"Balance: {balance} 🪙")
    return embed


async def _panel_data(
    user_id: int,
    guild_id: int,
) -> tuple[farm_mod.FarmState, int, int, str | None]:
    """Read the settled state, balance, seconds-to-full, and the away blurb."""
    status = await farm_workflow.get_status(user_id, guild_id)
    balance = await db.get_coins(user_id, guild_id)
    to_full = farm_mod.seconds_until_full(status.state, int(time.time()))
    away = idle_summary.summarize_idle_gain(
        status.eggs_gained,
        status.elapsed_seconds,
        noun_singular="egg",
        noun_plural="eggs",
        capped=status.at_capacity,
        capped_note=_COOP_FULL_NOTE,
    )
    return status.state, balance, to_full, away


async def open_farm_panel(
    user: discord.Member | discord.User,
    guild_id: int,
) -> tuple[discord.Embed, FarmMenuView]:
    """Build the main farm panel ``(embed, view)`` for *user* in *guild_id*.

    The one entry point shared by ``!farm``, the Help hook, and the Explore-world
    opener, so none of them duplicate the read-then-build sequence.
    """
    state, balance, to_full, away = await _panel_data(user.id, guild_id)
    return (
        build_farm_embed(
            state,
            balance,
            seconds_to_full=to_full,
            away_summary=away,
        ),
        FarmMenuView(user, guild_id),
    )


class FarmMenuView(HubView):
    """The main idle-farm panel (Collect · Shop · Refresh)."""

    SUBSYSTEM = "farm"

    def __init__(self, author: discord.Member | discord.User, guild_id: int) -> None:
        super().__init__(author)
        self.guild_id = guild_id

    async def _redraw(
        self,
        interaction: discord.Interaction,
        flash: str | None,
    ) -> None:
        state, balance, to_full, away = await _panel_data(
            self._author.id,
            self.guild_id,
        )
        # Redraw onto a fresh view instance so the panel's timeout clock resets
        # on every interaction (and the classifier sees a real in-place update).
        view = FarmMenuView(self._author, self.guild_id)
        carry_back(self, view)
        embed = build_farm_embed(
            state,
            balance,
            seconds_to_full=to_full,
            away_summary=away,
        )
        if flash:
            embed.description = f"{flash}\n\n{embed.description}"
        await safe_edit(interaction, embed=embed, view=view, replace_panel=True)

    @discord.ui.button(label="Collect", emoji="🥚", style=discord.ButtonStyle.success)
    async def collect_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not await safe_defer(interaction):
            return
        result = await farm_workflow.collect(self._author.id, self.guild_id)
        flash = result.message
        if result.success and result.xp_note:
            flash = f"{flash}\n{result.xp_note}"
        await self._redraw(interaction, flash)

    @discord.ui.button(label="Shop", emoji="🛒", style=discord.ButtonStyle.primary)
    async def shop_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not await safe_defer(interaction):
            return
        # With the prices: a shop without them asked for a purchase first.
        state, balance, *_rest = await _panel_data(self._author.id, self.guild_id)
        view = FarmShopView(self._author, self.guild_id)
        carry_back(self, view)
        await safe_edit(
            interaction,
            replace_panel=True,
            embed=build_shop_embed(state, balance),
            view=view,
        )

    @discord.ui.button(label="Refresh", emoji="🔄", style=discord.ButtonStyle.secondary)
    async def refresh_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if await safe_defer(interaction):
            await self._redraw(interaction, None)


class FarmShopView(HubView):
    """The farm shop sub-panel (Buy hen · Upgrade coop · Back)."""

    SUBSYSTEM = "farm"

    def __init__(self, author: discord.Member | discord.User, guild_id: int) -> None:
        super().__init__(author)
        self.guild_id = guild_id

    async def _redraw_shop(
        self,
        interaction: discord.Interaction,
        flash: str | None,
    ) -> None:
        state, balance, _, _ = await _panel_data(self._author.id, self.guild_id)
        view = FarmShopView(self._author, self.guild_id)
        carry_back(self, view)
        embed = build_shop_embed(state, balance)
        if flash:
            embed.description = f"{flash}\n\n{embed.description}"
        await safe_edit(interaction, embed=embed, view=view, replace_panel=True)

    @discord.ui.button(label="Buy hen", emoji="🐔", style=discord.ButtonStyle.primary)
    async def buy_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not await safe_defer(interaction):
            return
        result = await farm_workflow.buy_chicken(self._author.id, self.guild_id)
        await self._redraw_shop(interaction, result.message)

    @discord.ui.button(
        label="Upgrade coop",
        emoji="🏠",
        style=discord.ButtonStyle.secondary,
    )
    async def upgrade_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not await safe_defer(interaction):
            return
        result = await farm_workflow.upgrade_coop(self._author.id, self.guild_id)
        await self._redraw_shop(interaction, result.message)

    @discord.ui.button(label="Back", emoji="◀", style=discord.ButtonStyle.secondary)
    async def back_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not await safe_defer(interaction):
            return
        state, balance, to_full, away = await _panel_data(
            self._author.id,
            self.guild_id,
        )
        view = FarmMenuView(self._author, self.guild_id)
        carry_back(self, view)
        await safe_edit(
            interaction,
            replace_panel=True,
            embed=build_farm_embed(
                state,
                balance,
                seconds_to_full=to_full,
                away_summary=away,
            ),
            view=view,
        )

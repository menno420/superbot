"""Ephemeral shop sub-panels.

``_ShopView``      — standalone (used by !shop prefix command).
``_ShopSubView``   — wrapped in the economy panel flow with a Back button.
``_ShopSelect`` / ``_ShopPanelSelect`` — the item-picker dropdowns
(one each for the two contexts; both purchase through the atomic
``services.shop_purchase_workflow`` — coins + inventory in one
transaction, Q-0071).  The ``has_item``/``get_coins`` pre-checks here
are cosmetic fast-paths only; the workflow re-decides authoritatively
inside its transaction, so a raced click renders an error instead of
double-charging.
"""

from __future__ import annotations

import discord

from core.runtime import usage
from core.runtime.interaction_helpers import (
    is_private,
    safe_defer,
    safe_edit,
    safe_followup,
)
from services import shop_purchase_workflow
from services.economy_helpers import SHOP_ITEMS, _build_economy_embed
from services.server_logging import post_log_embed
from utils import db
from utils.ui_constants import SUCCESS_COLOR, WARNING_COLOR
from views.base import BaseView
from views.navigation import attach_back_button, attach_back_target


class _ShopView(BaseView):
    """Standalone shop — ownership/timeout/error handling from BaseView (RS10)."""

    def __init__(self, author: discord.Member | discord.User, guild_id: int):
        super().__init__(author, timeout=120)
        self.user_id = author.id
        self.guild_id = guild_id
        options = [
            discord.SelectOption(
                label=f"{d['emoji']} {name.replace('_', ' ').title()} — {d['price']:,} 🪙",
                value=name,
                description=d["desc"],
            )
            for name, d in SHOP_ITEMS.items()
        ]
        self.add_item(_ShopSelect(author.id, guild_id, options, self))


class _ShopSelect(discord.ui.Select):
    def __init__(self, user_id: int, guild_id: int, options, view: _ShopView):
        self._user_id = user_id
        self._guild_id = guild_id
        self._shop_view = view
        super().__init__(
            placeholder="Select an item to buy…",
            options=options,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        with usage.direct(interaction, "shop.select") as observed:
            item_name = self.values[0]
            uid, gid = self._user_id, self._guild_id
            data = SHOP_ITEMS[item_name]

            if await db.has_item(uid, gid, item_name):
                await interaction.response.send_message(
                    f"You already own a **{item_name}**!",
                    ephemeral=True,
                )
                observed.outcome = "denied"
                return

            bal = await db.get_coins(uid, gid)
            if bal < data["price"]:
                await interaction.response.send_message(
                    f"❌ Need **{data['price']:,}** 🪙 — you only have **{bal:,}** 🪙.",
                    ephemeral=True,
                )
                observed.outcome = "denied"
                return

            if not await safe_defer(interaction):
                observed.outcome = "error"
                return

            result = await shop_purchase_workflow.purchase_unique_item(
                gid,
                uid,
                item_name,
                data["price"],
                actor_id=uid,
            )
            if result.already_owned:
                await safe_followup(
                    interaction,
                    f"You already own a **{item_name}**!",
                    ephemeral=True,
                )
                observed.outcome = "denied"
                return
            if result.insufficient:
                await safe_followup(
                    interaction,
                    f"❌ Need **{data['price']:,}** 🪙 — "
                    f"you only have **{result.balance:,}** 🪙.",
                    ephemeral=True,
                )
                observed.outcome = "denied"
                return

            embed = discord.Embed(
                title=f"✅ Purchased: {data['emoji']} {item_name.replace('_', ' ').title()}",
                description=(f"**-{data['price']:,}** 🪙"),
                color=SUCCESS_COLOR,
            )
            private = is_private(interaction.message)
            if await safe_followup(interaction, embed=embed, ephemeral=private) is None:
                observed.outcome = "error"

            log_embed = discord.Embed(
                title="🛒 Shop Purchase",
                description=(
                    f"{interaction.user.mention} bought "
                    f"**{data['emoji']} {item_name.replace('_', ' ').title()}** "
                    f"for **{data['price']:,}** 🪙"
                ),
                color=WARNING_COLOR,
            )
            await post_log_embed(interaction.client, gid, log_embed)


class _ShopSubView(BaseView):
    """Shop sub-panel that edits the economy panel message — includes Back.

    Ownership/timeout/error handling come from BaseView (RS10).
    """

    def __init__(self, author: discord.Member | discord.User, guild_id: int):
        super().__init__(author, timeout=120)
        self.user_id = author.id
        self.guild_id = guild_id
        options = [
            discord.SelectOption(
                label=f"{d['emoji']} {name.replace('_', ' ').title()} — {d['price']:,} 🪙",
                value=name,
                description=d["desc"],
            )
            for name, d in SHOP_ITEMS.items()
        ]
        self.add_item(_ShopPanelSelect(author.id, guild_id, options, self))

        async def _build_parent(
            interaction: discord.Interaction,
        ) -> tuple[discord.Embed, discord.ui.View]:
            from views.economy.main_panel import EconomyPanelView

            embed = await _build_economy_embed(
                interaction.user,
                interaction.guild_id,
                private=is_private(interaction.message),
            )
            view = EconomyPanelView()
            # AB2: re-attach any propagated grandparent (typically Help)
            # so the rebuilt Economy panel keeps the back-to-Help chain.
            origin = getattr(self, "_back_target", None)
            if origin is not None:
                attach_back_target(view, origin)
            return embed, view

        attach_back_button(
            self,
            label="↩ Back",
            custom_id="economy:shop:back",
            parent_builder=_build_parent,
            row=1,
        )


class _ShopPanelSelect(discord.ui.Select):
    """Shop select that updates in-place within the economy panel flow."""

    def __init__(self, user_id: int, guild_id: int, options, view: _ShopSubView):
        self._user_id = user_id
        self._guild_id = guild_id
        self._shop_view = view
        super().__init__(placeholder="Select an item to buy…", options=options, row=0)

    async def callback(self, interaction: discord.Interaction):
        with usage.direct(interaction, "shop.select") as observed:
            item_name = self.values[0]
            uid, gid = self._user_id, self._guild_id
            data = SHOP_ITEMS[item_name]

            if await db.has_item(uid, gid, item_name):
                await interaction.response.send_message(
                    f"You already own a **{item_name}**!",
                    ephemeral=True,
                )
                observed.outcome = "denied"
                return

            bal = await db.get_coins(uid, gid)
            if bal < data["price"]:
                await interaction.response.send_message(
                    f"❌ Need **{data['price']:,}** 🪙 — you only have **{bal:,}** 🪙.",
                    ephemeral=True,
                )
                observed.outcome = "denied"
                return

            if not await safe_defer(interaction):
                observed.outcome = "error"
                return

            result = await shop_purchase_workflow.purchase_unique_item(
                gid,
                uid,
                item_name,
                data["price"],
                actor_id=uid,
            )
            if result.already_owned:
                await safe_followup(
                    interaction,
                    f"You already own a **{item_name}**!",
                    ephemeral=True,
                )
                observed.outcome = "denied"
                return
            if result.insufficient:
                await safe_followup(
                    interaction,
                    f"❌ Need **{data['price']:,}** 🪙 — "
                    f"you only have **{result.balance:,}** 🪙.",
                    ephemeral=True,
                )
                observed.outcome = "denied"
                return

            embed = discord.Embed(
                title=f"✅ Purchased: {data['emoji']} {item_name.replace('_', ' ').title()}",
                description=(
                    f"**-{data['price']:,}** 🪙\n\n"
                    "Click **↩ Back** to return to the economy panel."
                ),
                color=SUCCESS_COLOR,
            )
            if not await safe_edit(interaction, embed=embed, view=self._shop_view):
                observed.outcome = "error"

            log_embed = discord.Embed(
                title="🛒 Shop Purchase",
                description=(
                    f"{interaction.user.mention} bought "
                    f"**{data['emoji']} {item_name.replace('_', ' ').title()}** "
                    f"for **{data['price']:,}** 🪙"
                ),
                color=WARNING_COLOR,
            )
            await post_log_embed(interaction.client, gid, log_embed)

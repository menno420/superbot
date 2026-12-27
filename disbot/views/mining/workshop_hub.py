"""Workshop sub-hub — the "make, repair & trade" group of the mining hub.

Part of the Option A hub declutter (owner-directed, 2026-06-15;
``docs/planning/mining-hub-redesign-2026-06-15.md``): the main mining hub shrinks
from 16 buttons to 6, and this sub-hub absorbs the production/economy actions —
**Craft** (the consolidated Build + Craft + Recipes entry), **Repair**, **Forge**,
and **Market**.

Each button opens the existing panel **in place** (the ``main_panel`` child-opener
pattern); this view owns no game logic, it only groups. Writes still flow through
``services.mining_workflow`` from inside those panels.
"""

from __future__ import annotations

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit
from utils import db
from utils.mining import market, structures, workshop
from utils.mining.recipes import load_recipes
from utils.ui_constants import MINING_COLOR
from views.base import HubView


async def build_workshop_hub_embed(user_id: int, guild_id: int) -> discord.Embed:
    """What each part of the workshop can do for you right now."""
    suid = str(user_id)
    inventory = await db.get_mining_inventory(suid, guild_id)
    wear = await db.get_gear_wear(suid, guild_id)
    last_broken = await db.get_last_broken(suid, guild_id)
    built = await db.get_structures(user_id, guild_id)
    forge = built.get(structures.FORGE, 0)

    ready = workshop.craftable_now(load_recipes(), inventory, forge)
    if ready:
        more = f" and {len(ready) - 3} more" if len(ready) > 3 else ""
        craft = f"you can make {', '.join(ready[:3])}{more}"
    else:
        craft = "not enough materials for anything yet"

    costs = [
        cost
        for item, left in wear.items()
        if inventory.get(item, 0) > 0
        and (cost := workshop.repair_cost(item, left)) is not None
    ]
    if last_broken:
        repair = f"your {last_broken} broke, replace it here"
    elif costs:
        repair = f"{len(costs)} worn, from {min(costs)} 🪙"
    else:
        repair = "nothing is worn"

    forge_line = (
        structures.forge_level_name(forge)
        if forge
        else "not built, needed for gold and diamond gear"
    )
    ore = sum(qty * price for _, qty, price in market.sellable_inventory(inventory))
    trade = f"your ore is worth {ore} 🪙" if ore else "buy gear, or sell ore later"
    return discord.Embed(
        title="🔨 Workshop",
        description=(
            f"**🔨 Craft**: {craft}\n"
            f"**🛠️ Repair**: {repair}\n"
            f"**🔥 Forge**: {forge_line}\n"
            f"**🛒 Market**: {trade}"
        ),
        color=MINING_COLOR,
    )


class MiningWorkshopHubView(HubView):
    """Sub-hub grouping Craft / Repair / Forge / Market; a child of the mining hub."""

    SUBSYSTEM = "mining"

    def __init__(self, author: discord.Member | discord.User, guild_id: int) -> None:
        super().__init__(author)
        self.guild_id = guild_id

    @discord.ui.button(label="🔨 Craft", style=discord.ButtonStyle.primary, row=0)
    async def craft_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not await safe_defer(interaction):
            return
        # Craft = the recipe browser (browse + craft by category). It subsumes the
        # old Build modal — one crafting surface (owner consolidation 2026-06-15).
        from views.mining.recipe_browser import (
            MiningRecipeBrowserView,
            build_recipe_embed,
        )

        embed = await build_recipe_embed(self._author.id, self.guild_id)
        view = await MiningRecipeBrowserView.create(self._author, self.guild_id)
        await safe_edit(interaction, embed=embed, view=view, attachments=[])

    @discord.ui.button(label="🛠️ Repair", style=discord.ButtonStyle.secondary, row=0)
    async def repair_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not await safe_defer(interaction):
            return
        from views.mining.workshop_panel import (
            MiningWorkshopView,
            build_workshop_embed,
        )

        embed = await build_workshop_embed(self._author.id, self.guild_id)
        view = await MiningWorkshopView.create(self._author, self.guild_id)
        await safe_edit(interaction, embed=embed, view=view, attachments=[])

    @discord.ui.button(label="🔥 Forge", style=discord.ButtonStyle.secondary, row=1)
    async def forge_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not await safe_defer(interaction):
            return
        from views.mining.forge_panel import MiningForgeView, build_forge_embed

        embed = await build_forge_embed(self._author.id, self.guild_id)
        view = MiningForgeView(self._author, self.guild_id)
        await safe_edit(interaction, embed=embed, view=view, attachments=[])

    @discord.ui.button(label="🛒 Market", style=discord.ButtonStyle.secondary, row=1)
    async def market_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not await safe_defer(interaction):
            return
        from views.mining.market_panel import MiningMarketView, build_market_embed

        embed = await build_market_embed(self._author.id, self.guild_id)
        view = MiningMarketView(self._author, self.guild_id)
        await safe_edit(interaction, embed=embed, view=view, attachments=[])

    @discord.ui.button(label="↩ Mining Hub", style=discord.ButtonStyle.secondary, row=2)
    async def back_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        from views.mining.main_panel import MiningHubView, build_overview_embed

        embed = await build_overview_embed(
            self._author.id,
            self.guild_id,
            name=getattr(self._author, "display_name", None),
        )
        await interaction.response.edit_message(
            embed=embed,
            view=MiningHubView(owner_id=interaction.user.id),
            attachments=[],
        )
        self.stop()


__all__ = ["MiningWorkshopHubView", "build_workshop_hub_embed"]

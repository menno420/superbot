"""Character screen of the mining game: your card, with what belongs to you below.

The card itself (level, gear, deeds, picture) is what the Character button
opens; there is no list of buttons first. Every button edits this one message.
Writes go through ``services.mining_workflow`` from the panels it opens.
"""

from __future__ import annotations

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit
from utils import db
from utils.mining import capacity, items
from utils.ui_constants import MINING_COLOR
from views.base import HubView

KIND_LABELS: dict[str, str] = {
    "resource": "⛏️ Resources",
    "tool": "🛠️ Gear",
    "consumable": "🧨 To use",
    "structure": "🏛️ Buildings",
    "treasure": "💎 Treasure",
}


def list_items(embed: discord.Embed, store: dict[str, int]) -> None:
    """Add what is in *store*, one field per kind, several items on a line."""
    for kind, rows in items.summarize_inventory(store):
        shown: list[str] = []
        length = 0
        for name, count in rows:
            part = f"**{count}** {name}"
            length += len(part) + 3
            if length > 950:  # a field holds 1024 characters
                shown.append("…")
                break
            shown.append(part)
        embed.add_field(
            name=KIND_LABELS.get(kind.value, kind.value.title()),
            value=" · ".join(shown),
            inline=False,
        )


async def build_inventory_embed(user_id: int, guild_id: int) -> discord.Embed:
    """What is in your pack."""
    inventory = await db.get_mining_inventory(str(user_id), guild_id)
    embed = discord.Embed(title="🎒 Your pack", color=MINING_COLOR)
    bought = {
        name: count
        for name, count in (await db.get_inventory(user_id, guild_id)).items()
        if count > 0
    }
    if bought:
        embed.add_field(
            name="🛒 From the shop",
            value=" · ".join(
                f"**{count}** {name.replace('_', ' ')}"
                for name, count in sorted(bought.items())
            )[:1024],
            inline=False,
        )
    if not any(count > 0 for count in inventory.values()):
        embed.description = "Empty. ⛏️ Mine and 🌲 Harvest fill it."
        if bought:
            embed.description = "Nothing mined yet. ⛏️ Mine and 🌲 Harvest do that."
        return embed
    pack = capacity.pack_status(inventory)
    embed.description = (
        f"{pack.used}/{pack.cap} kinds of items, "
        f"worth **{items.total_value(inventory)}** 🪙"
    )
    list_items(embed, inventory)
    return embed


class MiningCharacterHubView(HubView):
    """Pack, gear, skills, vault, titles and home; a child of the mining hub."""

    SUBSYSTEM = "mining"

    def __init__(self, author: discord.Member | discord.User, guild_id: int) -> None:
        super().__init__(author)
        self.guild_id = guild_id

    async def _open(
        self,
        interaction: discord.Interaction,
        embed: discord.Embed,
        view: discord.ui.View,
        image: discord.File | None = None,
    ) -> None:
        """Show another screen in this message; without *image* the card goes."""
        await safe_edit(
            interaction,
            embed=embed,
            view=view,
            attachments=[image] if image is not None else [],
        )

    @discord.ui.button(label="🎒 Pack", style=discord.ButtonStyle.primary, row=0)
    async def inventory_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ):
        if not await safe_defer(interaction):
            return
        embed = await build_inventory_embed(self._author.id, self.guild_id)
        await self._open(interaction, embed, self)

    @discord.ui.button(label="🧰 Gear", style=discord.ButtonStyle.secondary, row=0)
    async def gear_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not await safe_defer(interaction):
            return
        from views.mining.gear_panel import (
            MiningGearView,
            build_gear_embed,
            render_gear_doll,
        )

        embed = await build_gear_embed(self._author.id, self.guild_id)
        view = await MiningGearView.create(self._author, self.guild_id)
        doll = await render_gear_doll(embed, self._author.id, self.guild_id)
        await self._open(interaction, embed, view, doll)

    @discord.ui.button(label="🌳 Skills", style=discord.ButtonStyle.secondary, row=0)
    async def skills_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not await safe_defer(interaction):
            return
        from views.mining.skills_panel import build_skills

        embed, view = await build_skills(self._author, self.guild_id)
        await self._open(interaction, embed, view)

    @discord.ui.button(label="🏦 Vault", style=discord.ButtonStyle.secondary, row=1)
    async def vault_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not await safe_defer(interaction):
            return
        from views.mining.vault_panel import MiningVaultView, build_vault_embed

        embed = await build_vault_embed(self._author.id, self.guild_id)
        view = await MiningVaultView.create(self._author, self.guild_id)
        await self._open(interaction, embed, view)

    @discord.ui.button(label="🏆 Titles", style=discord.ButtonStyle.secondary, row=1)
    async def titles_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not await safe_defer(interaction):
            return
        from views.mining.titles_panel import MiningTitlesView, build_titles_embed

        embed = await build_titles_embed(self._author.id, self.guild_id)
        view = await MiningTitlesView.create(self._author, self.guild_id)
        await self._open(interaction, embed, view)

    @discord.ui.button(label="🏠 Home", style=discord.ButtonStyle.secondary, row=1)
    async def home_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not await safe_defer(interaction):
            return
        from views.mining.home_panel import MiningHomeView, build_home_embed

        embed = await build_home_embed(self._author.id, self.guild_id)
        await self._open(
            interaction,
            embed,
            MiningHomeView(self._author, self.guild_id),
        )

    @discord.ui.button(
        label="🧭 Choose character",
        style=discord.ButtonStyle.success,
        row=2,
    )
    async def character_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        from views.mining.character_choice import open_choice

        if await open_choice(interaction, self._author, self.guild_id):
            self.stop()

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


__all__ = ["MiningCharacterHubView", "build_inventory_embed", "list_items"]

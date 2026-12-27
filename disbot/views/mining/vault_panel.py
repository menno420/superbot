"""Mining vault panel — a per-player safe stash (brainstorm §7.5).

An ephemeral child of the mining hub.  The vault is a protected store separate
from the active mining pack: depositing moves items out of ``mining_inventory``
into ``mining_vault``, withdrawing moves them back.  Every move runs through
:mod:`services.mining_workflow` (one transaction per operation — Q-0071/RS02);
this view is only the lists and buttons that call it.

v2 (Slice A) gives the vault an **upgradeable capacity** (distinct item-types):
the ⬆️ Upgrade button / ``!vaultupgrade`` spend coins to add room — a gentle
coin sink.  Capacity is *soft*: deposits are never blocked (owner: no hard
cap), the panel only nudges when you are over capacity.  See
``docs/planning/mining-structures-skill-tree-plan-2026-06-14.md`` Slice A.
"""

from __future__ import annotations

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit
from services import mining_workflow
from utils import db
from utils.mining import capacity, items
from utils.mining.market import TradeResult
from utils.ui_constants import ERROR_COLOR, MINING_COLOR, SUCCESS_COLOR
from views.base import HubView
from views.mining.character_hub import list_items
from views.mining.more_select import MoreSelect


async def build_vault_embed(
    user_id: int,
    guild_id: int,
    *,
    note: str = "",
) -> discord.Embed:
    """The vault embed: what's stashed (grouped), its value, and how to move items."""
    suid = str(user_id)
    vault = await db.get_vault(suid, guild_id)
    level = await db.get_vault_level(suid, guild_id)
    status = capacity.vault_status(vault, level)
    lines = [note, ""] if note else []
    if vault:
        lines.append(
            f"{status.used}/{status.cap} kinds of items, "
            f"worth **{items.total_value(vault)}** 🪙",
        )
    else:
        lines.append(
            "Empty. What you put here is safe and takes no room in your pack.",
        )
    over_cap_nudge = capacity.vault_warning(status)
    if over_cap_nudge:
        lines.append(over_cap_nudge)
    price = capacity.vault_upgrade_cost(level)
    if price is not None:
        lines.append(
            f"⬆️ An upgrade costs **{price:,}** 🪙 and makes room for "
            f"{capacity.vault_capacity(level + 1)} kinds.",
        )
    embed = discord.Embed(
        title="🏦 Vault",
        description="\n".join(lines),
        color=MINING_COLOR,
    )
    list_items(embed, vault)
    embed.set_footer(text="Not all of it? !stash iron 5 · !unstash iron 5")
    return embed


class _MoveSelect(MoreSelect):
    """Move every one of an item in or out, by picking it."""

    def __init__(self, store: dict[str, int], *, into_vault: bool) -> None:
        self._into_vault = into_vault
        self._store = {name: count for name, count in store.items() if count > 0}
        by_value = sorted(
            self._store,
            key=lambda name: (-items.total_value({name: self._store[name]}), name),
        )
        super().__init__(
            [
                discord.SelectOption(
                    label=f"{self._store[name]} {name}"[:100],
                    value=name,
                )
                for name in by_value
            ],
            placeholder="📥 Put away…" if into_vault else "📤 Take out…",
            row=0 if into_vault else 1,
        )

    async def picked(self, interaction: discord.Interaction, value: str) -> None:
        view: MiningVaultView = self.view  # type: ignore[assignment]
        move = (
            mining_workflow.vault_deposit
            if self._into_vault
            else mining_workflow.vault_withdraw
        )
        result = await move(
            view._author.id,
            view.guild_id,
            value,
            self._store[value],
        )
        await view.show(interaction, result)


class MiningVaultView(HubView):
    """Deposit / withdraw / stash-all panel; a child of the mining hub."""

    SUBSYSTEM = "mining"

    def __init__(self, author: discord.Member | discord.User, guild_id: int) -> None:
        super().__init__(author)
        self.guild_id = guild_id

    @classmethod
    async def create(
        cls,
        author: discord.Member | discord.User,
        guild_id: int,
    ) -> MiningVaultView:
        """The lists hold what you own, so they are read first."""
        view = cls(author, guild_id)
        pack = await db.get_mining_inventory(str(author.id), guild_id)
        vault = await db.get_vault(str(author.id), guild_id)
        for store, into_vault in ((pack, True), (vault, False)):
            if any(count > 0 for count in store.values()):
                view.add_item(_MoveSelect(store, into_vault=into_vault))
        return view

    async def show(self, interaction: discord.Interaction, result: TradeResult) -> None:
        """Redraw after a move, with lists that match what you own now."""
        embed = await build_vault_embed(
            self._author.id,
            self.guild_id,
            note=("✅ " if result.ok else "❌ ") + result.message,
        )
        embed.color = SUCCESS_COLOR if result.ok else ERROR_COLOR
        view = await MiningVaultView.create(self._author, self.guild_id)
        await safe_edit(interaction, embed=embed, view=view)
        self.stop()

    @discord.ui.button(
        label="📦 Stash All Ore",
        style=discord.ButtonStyle.primary,
        row=2,
    )
    async def stash_all_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ):
        if not await safe_defer(interaction):
            return
        result = await mining_workflow.vault_deposit_all_resources(
            self._author.id,
            self.guild_id,
        )
        await self.show(interaction, result)

    @discord.ui.button(label="⬆️ Upgrade", style=discord.ButtonStyle.secondary, row=2)
    async def upgrade_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ):
        if not await safe_defer(interaction):
            return
        result = await mining_workflow.vault_upgrade(self._author.id, self.guild_id)
        await self.show(interaction, result)

    @discord.ui.button(label="↩ Mining Hub", style=discord.ButtonStyle.secondary, row=3)
    async def back_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        # Late import keeps the module-load graph acyclic (the hub imports this).
        from views.mining.main_panel import MiningHubView, build_overview_embed

        embed = await build_overview_embed(
            self._author.id,
            self.guild_id,
            name=getattr(self._author, "display_name", None),
        )
        view = MiningHubView(owner_id=interaction.user.id)
        await interaction.response.edit_message(embed=embed, view=view)
        self.stop()


__all__ = ["MiningVaultView", "build_vault_embed"]

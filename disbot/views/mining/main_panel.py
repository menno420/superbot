"""Mining hub PersistentView + Build modal — extracted from ``cogs/mining_cog.py``.

Pattern B placement per ``docs/architecture.md`` §"PersistentView
placement": the view lives in views/ and the cog re-exports for the
persistent-view registry side-effect.

Option A declutter (owner-directed, 2026-06-15;
``docs/planning/mining-hub-redesign-2026-06-15.md``): the main hub is six
buttons — **⛏️ Mine · 🌲 Harvest · 🗺️ Explore · 🧍 Character · 🧰 Gear ·
🔨 Workshop** — and everything else moved into a sub-hub or the Mine action:

- **🧍 Character** sub-hub (``character_hub``): Overview · Inventory · Stats ·
  Skills · Vault · Home.
- **🗺️ Explore**: forwards to the top-level federated Explore world hub
  (``views.explore.world_hub``), the open-world "town square" routing into each
  game (Mine · Fish · …). Re-parented out of mining by the Explore-hub spine
  plan (PR 1); *distinct* from the old depth-tied mining random-event
  "explore", which folded into the Mine action.
- **🔨 Workshop** sub-hub (``workshop_hub``): Craft · Repair · Forge · Market.
- **⛏️ Mine** (``MineGridView``) is the grid navigator (PR 3): roam the (x, y, z)
  seed-deterministic world with six movement buttons + Mine here. It replaced the
  interim linear Descend/Ascend ``MineView``.

The Mine button opens an in-place ``MineGridView`` from
``views.mining.grid_mine_view``.

Navigation rule (PR #1 menu-lifecycle fix): the hub does not ship a
root-level "↩ Overview" button. Action buttons themselves are the
navigation surface; sub-hubs return via their own "↩ Mining Hub" button.
"""

from __future__ import annotations

import time

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from core.runtime.persistent_views import PersistentView, register
from services import mining_workflow
from utils import db, equipment
from utils.mining import capacity, energy, items, workshop, world
from utils.mining.next_step import next_step
from utils.ui_constants import MINING_COLOR, SUCCESS_COLOR
from views.mining.grid_mine_view import MineGridView, build_grid_embed

# Only for a menu that is restored without knowing whose it is.
_ABOUT = "Dig for ore, make better gear from it, and dig deeper."


async def build_overview_embed(
    user_id: int,
    guild_id: int,
    *,
    name: str | None = None,
    note: str = "",
) -> discord.Embed:
    """Where you are, what you have, and the one thing worth doing next.

    *note* is the result of an action, shown above it. The buttons are not
    explained here: that text pushed everything else off a phone screen.
    """
    suid = str(user_id)
    inventory = await db.get_mining_inventory(suid, guild_id)
    equipped = await db.get_equipment(suid, guild_id)
    wear = await db.get_gear_wear(suid, guild_id)
    depth = await db.get_depth(suid, guild_id)
    last_broken = await db.get_last_broken(suid, guild_id)
    e_state = energy.EnergyState(*await db.get_energy(suid, guild_id))
    e_now = energy.settle(e_state, int(time.time())).current

    def _gear_line(emoji: str, slot: str) -> str:
        item = equipped.get(slot)
        if not item:
            return f"{emoji} No {slot}"
        maximum = equipment.max_durability(item)
        if maximum is None:
            return f"{emoji} {item.title()}"
        bar = workshop.durability_bar(wear.get(item, maximum), maximum)
        return f"{emoji} {item.title()} {bar}"

    pack = capacity.pack_status(inventory)
    step = next_step(
        inventory,
        equipped,
        energy_now=e_now,
        last_broken=last_broken,
    )
    lines = [
        world.describe_position(depth),
        energy.bar(e_now),
        _gear_line("🧰", equipment.TOOL),
        _gear_line("💡", equipment.LIGHT),
        f"🎒 {pack.used}/{pack.cap} kinds of items, "
        f"worth **{items.total_value(inventory)}** 🪙",
    ]
    top = f"{note}\n\n" if note else ""
    return discord.Embed(
        title=f"⛏️ Mining · {name}" if name else "⛏️ Mining",
        description=f"{top}**Next:** {step}\n\n" + "\n".join(lines),
        color=SUCCESS_COLOR if note else MINING_COLOR,
    )


async def _edit_in_place(
    interaction: discord.Interaction,
    *,
    embed: discord.Embed,
    view: discord.ui.View,
    image: discord.File | None = None,
) -> None:
    """Edit the hub's anchor message in place, owning its optional image.

    The gear paper-doll renders *into* this one message (``image=...``) instead
    of a separate ephemeral follow-up that piles up on every click (the owner's
    2026-06-15 "too many ephemeral panels"). Every other action passes no image,
    which clears a prior card so it never lingers on the next screen.
    """
    await safe_edit(
        interaction,
        embed=embed,
        view=view,
        attachments=[image] if image is not None else [],
    )


@register
class MiningHubView(PersistentView):
    """Player-bound mining hub panel — the six Option A top actions."""

    SUBSYSTEM = "mining"

    def __init__(self, *, owner_id: int | None = None) -> None:
        super().__init__()
        self.owner_id = owner_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        # A registered fallback after restart has no verified live player.
        # Never let a passer-by redirect an old public panel to their account.
        if self.owner_id is not None and interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                "This panel isn't yours.", ephemeral=True
            )
            return False
        if not interaction.message or (
            self.owner_id is None and not interaction.message.flags.ephemeral
        ):
            await interaction.response.send_message(
                "Open a fresh mining panel with `!minemenu`.", ephemeral=True
            )
            return False
        if self.owner_id is not None:
            return True
        return await super().interaction_check(interaction)

    def build_embed(self) -> discord.Embed:
        return discord.Embed(
            title="⛏️ Mining",
            description=_ABOUT,
            color=MINING_COLOR,
        )

    @discord.ui.button(
        label="⛏️ Mine",
        style=discord.ButtonStyle.success,
        custom_id="mining:mine",
        row=0,
    )
    async def mine_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not await safe_defer(interaction):
            return
        if interaction.guild_id is None:
            await safe_followup(
                interaction,
                "Mining is only available inside a guild.",
                ephemeral=True,
            )
            return
        # PR 3: the Mine button opens the grid navigator (roam x/y/z + Mine here),
        # rendered in place on the hub message (clears a prior gear/inventory card).
        view = MineGridView(interaction.user, interaction.guild_id)
        embed = await build_grid_embed(interaction.user.id, interaction.guild_id)
        await _edit_in_place(interaction, embed=embed, view=view)
        view.message = interaction.message

    @discord.ui.button(
        label="🌲 Harvest",
        style=discord.ButtonStyle.primary,
        custom_id="mining:harvest",
        row=0,
    )
    async def harvest_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not await safe_defer(interaction):
            return
        if interaction.guild_id is None:
            await safe_followup(
                interaction,
                "Mining is only available inside a guild.",
                ephemeral=True,
            )
            return
        result = await mining_workflow.harvest(
            interaction.user.id,
            interaction.guild_id,
        )
        notes = (
            f"🌲 You chop **{result.amount}× wood**.",
            result.xp_note,
            result.pack_warning,
        )
        embed = await build_overview_embed(
            interaction.user.id,
            interaction.guild_id,
            name=interaction.user.display_name,
            note="\n".join(part for part in notes if part),
        )
        await _edit_in_place(interaction, embed=embed, view=self)

    @discord.ui.button(
        label="🗺️ Explore",
        style=discord.ButtonStyle.secondary,
        custom_id="mining:explore_hub",
        row=2,
    )
    async def explore_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not await safe_defer(interaction):
            return
        if interaction.guild_id is None:
            await safe_followup(
                interaction,
                "Mining is only available inside a guild.",
                ephemeral=True,
            )
            return
        # This forwards to the top-level federated Explore world hub (the
        # "town square"), re-parented out of mining by the Explore-hub spine
        # plan (PR 1). It is a DIFFERENT concept from the old depth-tied mining
        # random-event explore, which folded into the Mine action. The
        # custom_id (mining:explore_hub) is preserved so the persistent panel
        # button keeps working; only its destination changed. The world hub's
        # Mine entry walks back into the mining hub.
        from views.explore.world_hub import (
            ExploreWorldHubView,
            build_world_hub_embed,
        )
        from views.navigation import attach_back_button

        embed = build_world_hub_embed()
        view = ExploreWorldHubView(interaction.user, interaction.guild_id)

        # Explore is reached here as a CHILD of the mining hub (the !world
        # command opens the same hub as a root, which needs no back button).
        # Attach "↩ Mining Hub" externally — mirrors how Help/Games attach a
        # back button to the panels they open — so the player isn't stranded
        # in the world hub with no way back to mining.
        async def _back_to_mining(
            inter: discord.Interaction,
        ) -> tuple[discord.Embed, discord.ui.View]:
            back_embed = await build_overview_embed(
                inter.user.id,
                inter.guild_id,  # type: ignore[arg-type]
                name=getattr(inter.user, "display_name", None),
            )
            return back_embed, MiningHubView(owner_id=inter.user.id)

        attach_back_button(
            view,
            label="↩ Mining Hub",
            custom_id="explore:back_mining",
            parent_builder=_back_to_mining,
            row=4,
            error_message="Could not reload the Mining hub. Please try again.",
        )
        await _edit_in_place(interaction, embed=embed, view=view)

    @discord.ui.button(
        label="🧍 Character",
        style=discord.ButtonStyle.secondary,
        custom_id="mining:character",
        row=1,
    )
    async def character_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ):
        if not await safe_defer(interaction):
            return
        if interaction.guild_id is None:
            await safe_followup(
                interaction,
                "Mining is only available inside a guild.",
                ephemeral=True,
            )
            return
        from views.mining.character_hub import MiningCharacterHubView
        from views.mining.character_panel import build_character_card

        embed, card = await build_character_card(
            interaction.user.id,
            interaction.guild_id,
            name=interaction.user.display_name,
        )
        view = MiningCharacterHubView(interaction.user, interaction.guild_id)
        await _edit_in_place(interaction, embed=embed, view=view, image=card)

    @discord.ui.button(
        label="🧰 Gear",
        style=discord.ButtonStyle.secondary,
        custom_id="mining:gear",
        row=0,
    )
    async def gear_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not await safe_defer(interaction):
            return
        if interaction.guild_id is None:
            await safe_followup(
                interaction,
                "Mining is only available inside a guild.",
                ephemeral=True,
            )
            return
        # Lazy import: views→views child panel (mirrors the Workshop button).
        from views.mining.gear_panel import (
            MiningGearView,
            build_gear_embed,
            render_gear_doll,
        )

        embed = await build_gear_embed(interaction.user.id, interaction.guild_id)
        view = await MiningGearView.create(interaction.user, interaction.guild_id)
        # V-16: the paper-doll renders *into* this message (one self-replacing
        # panel) instead of a separate ephemeral follow-up that stacks per click.
        doll = await render_gear_doll(embed, interaction.user.id, interaction.guild_id)
        await _edit_in_place(interaction, embed=embed, view=view, image=doll)

    @discord.ui.button(
        label="🔨 Workshop",
        style=discord.ButtonStyle.secondary,
        custom_id="mining:workshop",
        row=1,
    )
    async def workshop_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ):
        if not await safe_defer(interaction):
            return
        if interaction.guild_id is None:
            await safe_followup(
                interaction,
                "Mining is only available inside a guild.",
                ephemeral=True,
            )
            return
        # Declutter (Option A, 2026-06-15): one Workshop sub-hub groups
        # Craft (consolidated build/craft/recipes) · Repair · Forge · Market.
        from views.mining.workshop_hub import (
            MiningWorkshopHubView,
            build_workshop_hub_embed,
        )

        embed = await build_workshop_hub_embed(
            interaction.user.id,
            interaction.guild_id,
        )
        view = MiningWorkshopHubView(interaction.user, interaction.guild_id)
        await _edit_in_place(interaction, embed=embed, view=view)

    @discord.ui.button(
        label="📖 How-to",
        style=discord.ButtonStyle.secondary,
        custom_id="mining:how_to",
        row=2,
    )
    async def how_to_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not await safe_defer(interaction):
            return
        if interaction.guild_id is None:
            await safe_followup(
                interaction,
                "Mining is only available inside a guild.",
                ephemeral=True,
            )
            return
        # Completion-cert punch-list #1: a dedicated one-screen how-mining-works
        # guide (the bar Fishing/Blackjack meet). Renders in place; returns via
        # the panel's own "↩ Mining Hub" back button.
        from views.mining.how_to_panel import MiningHowToView, build_how_to_embed

        embed = build_how_to_embed()
        view = MiningHowToView(interaction.user, interaction.guild_id)
        await _edit_in_place(interaction, embed=embed, view=view)


class _BuildModal(discord.ui.Modal, title="Build a Structure"):  # type: ignore[call-arg]
    """Modal launched by the Build button — validates inventory then crafts."""

    structure = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="Structure name",
        placeholder="e.g. stone hut, iron pickaxe",
        max_length=100,
    )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            await interaction.response.send_message(
                "Mining is only available inside a guild.",
                ephemeral=True,
            )
            return
        # One shared craft implementation (atomic materials+product
        # transaction) serves this modal, !build/!craft, and the Workshop
        # panel — services/mining_workflow.py (RS02).
        from utils.mining.names import resolve_item_name
        from utils.mining.recipes import load_recipes

        wanted = self.structure.value
        wanted = resolve_item_name(wanted, load_recipes()) or wanted
        result = await mining_workflow.craft(
            interaction.user.id,
            interaction.guild_id,
            wanted,
        )
        await interaction.response.send_message(
            f"{interaction.user.mention} {result.message}",
            ephemeral=True,
        )

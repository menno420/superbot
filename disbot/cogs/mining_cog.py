"""Mining subsystem — Discord plumbing only (S4.1 decomposition).

Domain logic, UI components, and modals have moved to their own
modules per ``docs/architecture.md`` §"Subsystem decomposition":

    utils/mining/                  — pure domain (items, rewards, world, grid…)
    services/mining_workflow.py    — the audited write boundary (RS02)
    views/mining/grid_mine_view.py — !mine grid navigator (roam x/y/z + Mine here)
    views/mining/main_panel.py     — MiningHubView (PersistentView) + _BuildModal

This file hosts only commands, the cog lifecycle, and the
help-menu hook.  ``MiningHubView`` is imported below so the
``@register`` side-effect populates the persistent-view registry at
cog-load time (Pattern B per §"PersistentView placement").
"""

from __future__ import annotations

import logging

import discord
from discord.ext import commands

from core.runtime.permission_checks import member_has_perms_or_owner
from services import mining_workflow, skill_service
from utils import db, equipment, skill_trees
from utils.mining import market, world
from utils.mining.items import catalog_names
from utils.mining.names import resolve_item_name
from utils.mining.recipes import load_recipes
from views.games.menu_picture import put_above
from views.mining import MineGridView, MiningHubView  # noqa: F401 — re-exported
from views.mining.grid_mine_view import build_grid_embed
from views.mining.main_panel import build_overview_embed

# Pattern B re-export: importing this triggers @register on MiningHubView
# so message_anchor_manager.restore_anchors() finds the class at on_ready.
from views.private_panel import Panel, launch_private

logger = logging.getLogger("bot.cogs.mining")


class MiningCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # PR M3: mining commands require a guild context.
    async def cog_check(self, ctx):
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        return True

    # ------------------------------------------------------------------ commands

    @commands.command()
    async def minemenu(self, ctx):
        """Open the mining hub panel."""

        async def open_game(
            interaction: discord.Interaction,
        ) -> tuple[discord.Embed, discord.ui.View]:
            embed, view = await self.build_help_menu_view(interaction)
            await put_above(view, embed, "mining", interaction)
            return embed, view

        await launch_private(ctx, open_game, permission="member")

    async def build_help_menu_view(
        self,
        interaction: discord.Interaction,
    ) -> tuple[discord.Embed, discord.ui.View]:
        """Help-menu direct-navigation hook (returns the mining hub panel).

        The live overview is an enrichment: navigation must not crash if its
        reads fail, so any error degrades to the stateless hub embed.
        """
        view = MiningHubView()
        if interaction.guild_id is None:
            return view.build_embed(), view
        try:
            embed = await build_overview_embed(
                interaction.user.id,
                interaction.guild_id,
                name=interaction.user.display_name,
            )
        except Exception:  # noqa: BLE001 — navigation must not crash Help
            logger.warning("mining overview unavailable; using static hub embed")
            return view.build_embed(), view
        return embed, view

    @commands.command()
    async def mine(self, ctx):
        """Open the grid Mine navigator — roam the world and dig."""

        async def build(interaction: discord.Interaction) -> Panel:
            return await build_grid_embed(
                interaction.user.id, ctx.guild.id
            ), MineGridView(interaction.user, ctx.guild.id)

        await launch_private(ctx, build, permission="member")

    @commands.command(
        name="fastmine",
        hidden=True,
        extras={"classification": "panel_action"},
    )
    async def fastmine(self, ctx):
        """One quick mining swing — no buttons (the old !fastmine, reborn)."""
        result = await mining_workflow.mine(ctx.author.id, ctx.guild.id)
        message = (
            f"{ctx.author.mention} mined **{result.amount}x {result.found}** "
            f"in {world.describe_position(result.depth)}!"
        )
        if result.wear.notes:
            message += "\n" + "\n".join(result.wear.notes)
        if result.xp_note:
            message += "\n" + result.xp_note
        if result.pack_warning:
            message += "\n" + result.pack_warning
        await ctx.send(message)

    @commands.command(hidden=True, extras={"classification": "panel_action"})
    async def chop(self, ctx):
        """Chop wood. If you have an 'axe', you'll collect double."""
        result = await mining_workflow.harvest(ctx.author.id, ctx.guild.id)
        message = (
            f"{ctx.author.mention} chopped wood and collected {result.amount}x wood!"
        )
        if result.xp_note:
            message += "\n" + result.xp_note
        if result.pack_warning:
            message += "\n" + result.pack_warning
        await ctx.send(message)

    @commands.command(
        name="mineinv",
        aliases=["mineinventory"],
        hidden=True,
        extras={"classification": "legacy_duplicate"},
    )
    async def mineinv(self, ctx):
        """Show your unified inventory (compatibility alias for !inventory)."""
        cmd = ctx.bot.get_command("inventory")
        if cmd:
            await ctx.invoke(cmd)
        else:
            await ctx.send("❌ Inventory system not loaded.", delete_after=10)

    @commands.command(
        name="minestats",
        hidden=True,
        extras={"classification": "panel_action"},
    )
    async def stats(self, ctx):
        """Your level, deepest place, gear and wealth (the character screen)."""
        await self.character(ctx)

    # ---------------------------------------------------------- build / crafting

    @commands.command(
        hidden=True,
        aliases=["craft"],
        extras={"classification": "panel_action"},
    )
    async def build(self, ctx, *, structure: str = None):
        """Build / craft an item from recipes (one shared, atomic implementation).

        Without a name it opens the crafting screen.
        """
        if structure is None:
            await self._open_crafting(ctx)
            return
        structure = resolve_item_name(structure, load_recipes()) or structure
        result = await mining_workflow.craft(ctx.author.id, ctx.guild.id, structure)
        await ctx.send(f"{ctx.author.mention} {result.message}")

    async def _open_crafting(self, ctx) -> None:
        async def build(interaction: discord.Interaction) -> Panel:
            from views.mining.recipe_browser import (
                MiningRecipeBrowserView,
                build_recipe_embed,
            )

            embed = await build_recipe_embed(interaction.user.id, ctx.guild.id)
            view = await MiningRecipeBrowserView.create(interaction.user, ctx.guild.id)
            return embed, view

        await launch_private(ctx, build, permission="member")

    @commands.command(hidden=True, extras={"classification": "panel_action"})
    async def buildlist(self, ctx):
        """Open the crafting screen: every recipe, by category."""
        await self._open_crafting(ctx)

    @commands.command(hidden=True, extras={"classification": "panel_action"})
    async def buildable(self, ctx):
        """Open the crafting screen, which starts with what you can make now."""
        await self._open_crafting(ctx)

    # ---------------------------------------------------------- explore / use

    @commands.command(hidden=True, extras={"classification": "panel_action"})
    async def explore(self, ctx):
        """Discover random events or items (driven by your gear and depth)."""
        result = await mining_workflow.explore(ctx.author.id, ctx.guild.id)
        message = (
            f"{ctx.author.mention} {result.text}\n"
            f"_{world.describe_position(result.depth)}_"
        )
        if result.wear.notes:
            message += "\n" + "\n".join(result.wear.notes)
        if result.xp_note:
            message += "\n" + result.xp_note
        if result.pack_warning:
            message += "\n" + result.pack_warning
        await ctx.send(message)

    @commands.command(hidden=True, extras={"classification": "hidden"})
    async def use(self, ctx, *, item: str = None):
        """Use a special item from your inventory (e.g., torch, dynamite)."""
        if not item:
            return await ctx.send("Please specify an item to use, e.g. `!use torch`.")
        item = resolve_item_name(item, catalog_names()) or item
        result = await mining_workflow.use_item(ctx.author.id, ctx.guild.id, item)
        if not result.ok:
            return await ctx.send(result.message)
        await ctx.send(f"{ctx.author.mention} {result.message}")

    @commands.command(hidden=True, extras={"classification": "hidden"})
    async def cook(self, ctx, *, fish: str = None):
        """Cook a caught fish into food at your campfire (refills mining energy).

        Usage: `!cook <fish>` or `!cook <amount> <fish>` (e.g. `!cook 3 minnow`).
        """
        if not fish:
            return await ctx.send(
                "Specify a fish to cook, e.g. `!cook minnow` (needs a 🔥 Campfire).",
            )
        amount = 1
        parts = fish.split()
        if len(parts) > 1 and parts[0].isdigit():
            amount = max(1, int(parts[0]))
            fish = " ".join(parts[1:])
        fish = resolve_item_name(fish, catalog_names()) or fish
        result = await mining_workflow.cook(ctx.author.id, ctx.guild.id, fish, amount)
        if not result.ok:
            return await ctx.send(result.message)
        await ctx.send(f"{ctx.author.mention} {result.message}")

    # ---------------------------------------------------------- gear / equipment

    @commands.command(hidden=True, extras={"classification": "hidden"})
    async def equip(self, ctx, *, item: str = None):
        """Equip a tool, light, or charm so its stats apply to your character."""
        if not item:
            return await self.gear(ctx)
        item = resolve_item_name(item, equipment.gear_names()) or item
        result = await mining_workflow.equip(ctx.author.id, ctx.guild.id, item)
        if not result.ok:
            return await ctx.send(result.message)
        await ctx.send(f"{ctx.author.mention} {result.message}")

    @commands.command(hidden=True, extras={"classification": "hidden"})
    async def unequip(self, ctx, *, slot: str = None):
        """Clear an equipment slot (tool, light, charm, or a combat piece)."""
        if not slot:
            return await self.gear(ctx)
        result = await mining_workflow.unequip(ctx.author.id, ctx.guild.id, slot)
        if not result.ok:
            return await ctx.send(result.message)
        await ctx.send(f"{ctx.author.mention} {result.message}")

    @commands.command(hidden=True, extras={"classification": "hidden"})
    async def gear(self, ctx):
        """Show your equipped gear, its condition, and the stats it grants."""

        async def build(interaction: discord.Interaction) -> Panel:
            from views.mining.gear_panel import (
                MiningGearView,
                build_gear_embed,
                render_gear_doll,
            )

            embed = await build_gear_embed(interaction.user.id, ctx.guild.id)
            view = await MiningGearView.create(interaction.user, ctx.guild.id)
            view.help_nav_card = await render_gear_doll(
                embed, interaction.user.id, ctx.guild.id
            )
            return embed, view

        await launch_private(ctx, build, permission="member")

    @commands.command(aliases=["loadouts"])
    async def loadout(self, ctx, action: str = None, *, name: str = None):
        """Save / swap named gear loadouts (e.g. mining, combat, fishing).

        `!loadout save <name>` snapshots your equipped gear · `!loadout <name>`
        (or `!loadout apply <name>`) swaps to it · `!loadout list` shows yours ·
        `!loadout delete <name>` removes one.
        """
        uid, gid = ctx.author.id, ctx.guild.id
        verb = (action or "").strip().lower()

        if verb in ("", "list", "ls"):

            async def saved(interaction: discord.Interaction) -> Panel:
                names = await mining_workflow.list_loadouts(interaction.user.id, gid)
                text = ", ".join(discord.utils.escape_markdown(n) for n in names)
                return discord.Embed(
                    title="Your loadouts",
                    description=(
                        text + "\nSwap with `!loadout <name>`."
                        if names
                        else "Equip gear, then use `!loadout save <name>`."
                    ),
                ), None

            await launch_private(ctx, saved, permission="member")
            return None

        if verb == "save":
            if not name:
                return await ctx.send("Name it, e.g. `!loadout save mining`.")
            result = await mining_workflow.save_loadout(uid, gid, name)
        elif verb in ("delete", "del", "remove", "rm"):
            if not name:
                return await ctx.send("Which one? e.g. `!loadout delete mining`.")
            result = await mining_workflow.delete_loadout(uid, gid, name)
        elif verb == "apply":
            if not name:
                return await ctx.send("Which one? e.g. `!loadout apply mining`.")
            result = await mining_workflow.apply_loadout(uid, gid, name)
        else:
            # Bare `!loadout <name>` is the common case: apply that loadout.
            target = action if not name else f"{action} {name}"
            result = await mining_workflow.apply_loadout(uid, gid, target)

        if not result.ok:
            return await ctx.send(result.message)
        await ctx.send(f"{ctx.author.mention} {result.message}")

    @commands.command(
        name="character",
        aliases=["char"],
        hidden=True,
        extras={"classification": "panel_action"},
    )
    async def character(self, ctx):
        """Show your full mining character — the paper-doll, location, stats, wealth."""

        async def build(
            interaction: discord.Interaction,
        ) -> tuple[discord.Embed, discord.ui.View]:
            from views.mining.character_hub import MiningCharacterHubView
            from views.mining.character_panel import build_character_card

            embed, card = await build_character_card(
                interaction.user.id,
                ctx.guild.id,
                name=interaction.user.display_name,
            )
            view = MiningCharacterHubView(interaction.user, ctx.guild.id)
            view.help_nav_card = card
            return embed, view

        await launch_private(ctx, build, permission="member")

    @commands.command(
        name="characters",
        aliases=["heroes"],
        hidden=True,
        extras={"classification": "panel_action"},
    )
    async def characters(self, ctx):
        """Choose who you are: Warrior, Scout, Mage, Healer or Wanderer."""

        async def build(interaction: discord.Interaction) -> Panel:
            from views.mining.character_choice import build_choice

            embed, view, picture = await build_choice(interaction.user, ctx.guild.id)
            view.help_nav_card = picture
            return embed, view

        await launch_private(ctx, build, permission="member")

    # ---------------------------------------------------------- world / descent

    @commands.command(hidden=True, extras={"classification": "panel_action"})
    async def descend(self, ctx):
        """Descend one mining band deeper (gated by your equipped light)."""
        result = await mining_workflow.descend(ctx.author.id, ctx.guild.id)
        if not result.moved:
            await ctx.send(
                f"{ctx.author.mention} can't descend any deeper. {result.hint}",
            )
            return
        message = (
            f"{ctx.author.mention} descended to "
            f"{world.describe_position(result.depth)}."
        )
        if result.xp_note:
            message += "\n" + result.xp_note
        await ctx.send(message)

    @commands.command(hidden=True, extras={"classification": "panel_action"})
    async def ascend(self, ctx):
        """Climb one mining band back toward the surface."""
        result = await mining_workflow.ascend(ctx.author.id, ctx.guild.id)
        if not result.moved:
            await ctx.send(f"{ctx.author.mention} is already at the Surface.")
            return
        await ctx.send(
            f"{ctx.author.mention} climbed up to "
            f"{world.describe_position(result.depth)}.",
        )

    @commands.command(
        name="mineworld",
        hidden=True,
        extras={"classification": "panel_action"},
    )
    async def mineworld(self, ctx, seed: int | None = None):
        """Show this server's mining world seed; admins reseed (`!mineworld 12345`).

        One shared, seed-deterministic world per server (Q-0173): everyone roams
        the same grid, so the seed is shareable — set two servers to the same
        number to share a world.
        """
        if seed is None:
            current = await db.get_world_seed(ctx.guild.id)
            await ctx.send(
                f"🌐 This server's mining world seed is **{current}**. "
                "Everyone here roams the same world — share the seed to compare "
                "maps. Server managers can reseed with `!mineworld <number>`.",
            )
            return
        if not member_has_perms_or_owner(ctx.author, manage_guild=True):
            await ctx.send("Only server managers can reseed the mining world.")
            return
        await mining_workflow.reseed_world(ctx.guild.id, seed)
        await ctx.send(
            f"🌐 Reseeded this server's mining world to **{seed}**. The whole grid "
            "regenerated; your position and explored map carry over.",
        )

    # ---------------------------------------------------------- market

    @commands.command(hidden=True, extras={"classification": "panel_action"})
    async def sell(self, ctx, item: str = None, amount: int = 1):
        """Sell raw resources for coins (e.g. `!sell diamond 5`)."""
        if not item:
            return await self.market_cmd(ctx)
        item = resolve_item_name(item, catalog_names()) or item
        result = await mining_workflow.sell(ctx.author.id, ctx.guild.id, item, amount)
        await ctx.send(f"{ctx.author.mention} {result.message}")

    @commands.command(
        name="sellall",
        hidden=True,
        extras={"classification": "panel_action"},
    )
    async def sell_all(self, ctx):
        """Sell every raw resource in your inventory for coins."""
        result = await mining_workflow.sell_all(ctx.author.id, ctx.guild.id)
        await ctx.send(f"{ctx.author.mention} {result.message}")

    @commands.command(hidden=True, extras={"classification": "panel_action"})
    async def buy(self, ctx, *, item: str = None):
        """Buy gear with coins (e.g. `!buy iron sword`)."""
        if not item:
            return await self.market_cmd(ctx)
        item = resolve_item_name(item, market.GEAR_SHOP) or item
        result = await mining_workflow.buy(ctx.author.id, ctx.guild.id, item)
        await ctx.send(f"{ctx.author.mention} {result.message}")

    @commands.command(
        name="market",
        hidden=True,
        extras={"classification": "panel_action"},
    )
    async def market_cmd(self, ctx):
        """Show the mining market — sellable resources + the gear shop."""

        async def build(interaction: discord.Interaction) -> Panel:
            from views.mining.market_panel import MiningMarketView, build_market_embed

            embed = await build_market_embed(interaction.user.id, ctx.guild.id)
            view = MiningMarketView(interaction.user, ctx.guild.id)
            return embed, view

        await launch_private(ctx, build, permission="member")

    # ---------------------------------------------------------------- vault

    @commands.command(
        name="vault",
        hidden=True,
        extras={"classification": "panel_action"},
    )
    async def vault_cmd(self, ctx):
        """Open your vault — a safe stash separate from your mining pack."""

        # cogs→views is allowed; one builder shared with the hub button.
        async def build(interaction: discord.Interaction) -> Panel:
            from views.mining.vault_panel import MiningVaultView, build_vault_embed

            embed = await build_vault_embed(interaction.user.id, ctx.guild.id)
            view = await MiningVaultView.create(interaction.user, ctx.guild.id)
            return embed, view

        await launch_private(ctx, build, permission="member")

    @commands.command(
        name="stash",
        hidden=True,
        extras={"classification": "panel_action"},
    )
    async def stash(self, ctx, item: str = None, amount: int = 1):
        """Deposit an item into your vault (e.g. `!stash diamond 5`)."""
        if not item:
            return await self.vault_cmd(ctx)
        item = resolve_item_name(item, catalog_names()) or item
        result = await mining_workflow.vault_deposit(
            ctx.author.id,
            ctx.guild.id,
            item,
            amount,
        )
        await ctx.send(f"{ctx.author.mention} {result.message}")

    @commands.command(
        name="unstash",
        hidden=True,
        extras={"classification": "panel_action"},
    )
    async def unstash(self, ctx, item: str = None, amount: int = 1):
        """Withdraw an item from your vault (e.g. `!unstash diamond 5`)."""
        if not item:
            return await self.vault_cmd(ctx)
        item = resolve_item_name(item, catalog_names()) or item
        result = await mining_workflow.vault_withdraw(
            ctx.author.id,
            ctx.guild.id,
            item,
            amount,
        )
        await ctx.send(f"{ctx.author.mention} {result.message}")

    @commands.command(
        name="vaultupgrade",
        hidden=True,
        extras={"classification": "panel_action"},
    )
    async def vaultupgrade(self, ctx):
        """Buy one vault-capacity tier with coins (e.g. more room to stash)."""
        result = await mining_workflow.vault_upgrade(ctx.author.id, ctx.guild.id)
        await ctx.send(f"{ctx.author.mention} {result.message}")

    # ---------------------------------------------------------------- skills

    @commands.command(
        name="skills",
        hidden=True,
        extras={"classification": "panel_action"},
    )
    async def skills_cmd(self, ctx):
        """Open your skill trees."""

        # cogs→views is allowed; one builder shared with the hub button.
        async def build(interaction: discord.Interaction) -> Panel:
            from views.mining.skills_panel import build_skills

            embed, view = await build_skills(interaction.user, ctx.guild.id)
            return embed, view

        await launch_private(ctx, build, permission="member")

    @commands.command(
        name="skill",
        hidden=True,
        extras={"classification": "panel_action"},
    )
    async def skill_cmd(self, ctx, *, name: str = ""):
        """Learn a skill by its name (e.g. `!skill strong arms`)."""
        if not name:
            return await self.skills_cmd(ctx)
        skill = skill_trees.find(name)
        if skill is None:
            await ctx.send(
                f"{ctx.author.mention} I don't know that skill. `!skills` shows them "
                "all.",
            )
            return None
        result = await skill_service.learn(ctx.guild.id, ctx.author.id, skill.key)
        await ctx.send(f"{ctx.author.mention} {result.message}")

    # ---------------------------------------------------------------- titles

    @commands.command(
        name="titles",
        hidden=True,
        extras={"classification": "panel_action"},
    )
    async def titles_cmd(self, ctx):
        """Open your titles — equip an earned title on your Character card."""

        # cogs→views is allowed; one builder shared with the skills-panel button.
        async def build(interaction: discord.Interaction) -> Panel:
            from views.mining.titles_panel import MiningTitlesView, build_titles_embed

            embed = await build_titles_embed(interaction.user.id, ctx.guild.id)
            view = await MiningTitlesView.create(interaction.user, ctx.guild.id)
            return embed, view

        await launch_private(ctx, build, permission="member")

    # ----------------------------------------------------------- forge

    @commands.command(
        name="forge",
        hidden=True,
        extras={"classification": "panel_action"},
    )
    async def forge_cmd(self, ctx):
        """Open the Forge — build it to unlock higher-tier gear crafting."""

        # cogs→views is allowed; one builder shared with the hub button.
        async def build(interaction: discord.Interaction) -> Panel:
            from views.mining.forge_panel import MiningForgeView, build_forge_embed

            embed = await build_forge_embed(interaction.user.id, ctx.guild.id)
            view = MiningForgeView(interaction.user, ctx.guild.id)
            return embed, view

        await launch_private(ctx, build, permission="member")

    # ------------------------------------------------------------- home

    @commands.command(
        name="home",
        hidden=True,
        extras={"classification": "panel_action"},
    )
    async def home_cmd(self, ctx):
        """Open the Home — build it to personalize your Character card."""

        # cogs→views is allowed; one builder shared with the hub button.
        async def build(interaction: discord.Interaction) -> Panel:
            from views.mining.home_panel import MiningHomeView, build_home_embed

            embed = await build_home_embed(interaction.user.id, ctx.guild.id)
            view = MiningHomeView(interaction.user, ctx.guild.id)
            return embed, view

        await launch_private(ctx, build, permission="member")

    # ---------------------------------------------------------- workshop

    @commands.command(
        name="workshop",
        hidden=True,
        extras={"classification": "panel_action"},
    )
    async def workshop_cmd(self, ctx):
        """Open the workshop: craft, repair, forge and market."""

        async def build(interaction: discord.Interaction) -> Panel:
            from views.mining.workshop_hub import (
                MiningWorkshopHubView,
                build_workshop_hub_embed,
            )

            embed = await build_workshop_hub_embed(interaction.user.id, ctx.guild.id)
            view = MiningWorkshopHubView(interaction.user, ctx.guild.id)
            return embed, view

        await launch_private(ctx, build, permission="member")

    @commands.command(hidden=True, extras={"classification": "panel_action"})
    async def repair(self, ctx, *, item: str = None):
        """Repair a worn gear item for coins (e.g. `!repair pickaxe`)."""
        if not item:

            async def build(interaction: discord.Interaction) -> Panel:
                from views.mining.workshop_panel import (
                    MiningWorkshopView,
                    build_workshop_embed,
                )

                embed = await build_workshop_embed(interaction.user.id, ctx.guild.id)
                view = await MiningWorkshopView.create(interaction.user, ctx.guild.id)
                return embed, view

            await launch_private(ctx, build, permission="member")
            return
        item = resolve_item_name(item, equipment.MAX_DURABILITY) or item
        result = await mining_workflow.repair(ctx.author.id, ctx.guild.id, item)
        await ctx.send(f"{ctx.author.mention} {result.message}")

    @commands.command(
        name="quickcraft",
        hidden=True,
        extras={"classification": "panel_action"},
    )
    async def quick_craft(self, ctx):
        """Re-craft the last gear item that broke and equip it."""
        result = await mining_workflow.quick_craft(ctx.author.id, ctx.guild.id)
        await ctx.send(f"{ctx.author.mention} {result.message}")

    # ---------------------------------------------------------------- admin

    @commands.command()
    async def reset_inventory(self, ctx, member: discord.Member):
        """Admin-only: reset a user's inventory in THIS guild (PR M3 — guild-scoped)."""
        if not member_has_perms_or_owner(ctx.author, administrator=True):
            return await ctx.send("You don't have permission to do that.")

        await mining_workflow.admin_reset(
            member.id,
            ctx.guild.id,
            actor_id=ctx.author.id,
        )
        await ctx.send(f"{member.name}'s inventory has been reset.")


async def setup(bot):
    await bot.add_cog(MiningCog(bot))

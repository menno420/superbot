"""``!setup`` / ``/setup``: the one setup screen.

Both open the same wizard as Server Management's **Setup** button.  The older
command names stay as aliases of ``!setup``.  The file and class keep their
``quicksetup`` names because the extension loader refers to them.
"""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from core.runtime.permission_checks import app_admin_or_owner


class QuickSetupCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.command(
        name="setup",
        aliases=["setupadvanced", "advancedsetup", "quicksetup", "essentialsetup"],
        extras={"alias_classification": "legacy_duplicate"},
    )
    @commands.guild_only()
    async def setup_cmd(self, ctx: commands.Context) -> None:
        """Set up this server, one step at a time."""
        # The entry checks authority itself, so a delegated setup admin gets in.
        from cogs.setup._wizard_entry import open_wizard_from_prefix

        await open_wizard_from_prefix(ctx)

    @app_commands.command(name="setup", description="Set up your server step by step.")
    @app_commands.default_permissions(administrator=True)
    @app_admin_or_owner()
    @app_commands.guild_only()
    async def setup_slash(self, interaction: discord.Interaction) -> None:
        """Set up this server, one step at a time."""
        from cogs.setup._wizard_entry import open_wizard_from_slash

        await open_wizard_from_slash(interaction)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(QuickSetupCog(bot))

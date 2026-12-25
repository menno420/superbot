"""Swear jar — count the server's swearing, per member.

When a server turns the jar on, every message is checked against the jar's
word list (the built-in list of common English swear words, plus the
server's own words). Each swear goes in the jar: the member's count goes up,
the message gets a 🫙 reaction, and — only when the server sets a fine — the
member pays that many coins per word into the jar.

Commands:

  - ``/swearjar show [member]`` · ``!swearjar [@member]`` — the jar: the
    server total, the top swearers, and your own (or a member's) count.
  - ``/swearjar reset [member]`` · ``!swearjar reset [@member]`` — empty one
    member's tally, or the whole jar (Manage Server, or the bot owner).

Off by default — a server turns it on in ``!settings`` → Swear jar, where it
also picks the words, the fine and the reaction. The jar only counts: it
never deletes a message (the Prohibited words filter does that). Only counts
are shown — never a word or a line a member wrote.
"""

from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from cogs.swearjar.stage import SWEARJAR_STAGE_NAME, SwearJarStage
from core.runtime.message_pipeline import register as register_stage
from core.runtime.message_pipeline import unregister as unregister_stage
from core.runtime.permission_checks import (
    app_perms_or_owner,
    perms_or_owner,
)
from services import swearjar_service
from services.swearjar_config import JAR_EMOJI, load_enabled

logger = logging.getLogger("bot.swearjar")

_COLOR = discord.Color.from_rgb(201, 148, 82)
_TOP = 10


def jar_embed(
    totals: swearjar_service.JarTotals,
    top: list[swearjar_service.MemberTally],
    you: swearjar_service.MemberTally | None,
    *,
    enabled: bool,
) -> discord.Embed:
    """The jar: server total, the leaderboard, and one member's count."""
    embed = discord.Embed(title=f"{JAR_EMOJI} Swear jar", color=_COLOR)
    line = f"**{totals.swears:,}** swears from **{totals.members:,}** members"
    if totals.coins:
        line += f" · 🪙 **{totals.coins:,}** coins in the jar"
    embed.description = line
    if top:
        medals = ("🥇", "🥈", "🥉")
        rows = []
        for i, tally in enumerate(top):
            mark = medals[i] if i < len(medals) else f"`{i + 1}.`"
            coins = f" · 🪙 {tally.coins:,}" if tally.coins else ""
            rows.append(f"{mark} <@{tally.user_id}> — **{tally.swears:,}**{coins}")
        embed.add_field(name="Biggest swearers", value="\n".join(rows), inline=False)
    else:
        embed.add_field(
            name="Biggest swearers", value="The jar is empty.", inline=False
        )
    if you is not None:
        coins = f" · paid 🪙 {you.coins:,}" if you.coins else ""
        embed.add_field(
            name="Count",
            value=f"<@{you.user_id}>: **{you.swears:,}**{coins}",
            inline=False,
        )
    if not enabled:
        embed.set_footer(
            text="The swear jar is off here. Staff can turn it on in !settings.",
        )
    return embed


class SwearjarCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def cog_load(self) -> None:
        from cogs.swearjar.schemas import register_schemas

        register_schemas()
        register_stage(SwearJarStage())

    def cog_unload(self) -> None:
        unregister_stage(SWEARJAR_STAGE_NAME)

    async def _jar(
        self,
        guild: discord.Guild,
        member_id: int | None,
    ) -> discord.Embed:
        from services import score_service

        if member_id is not None and member_id in await score_service.hidden_members(
            guild.id
        ):
            member_id = None
        totals = await swearjar_service.totals(guild.id)
        top = await swearjar_service.leaderboard(guild.id, _TOP)
        you = (
            await swearjar_service.member(guild.id, member_id)
            if member_id is not None
            else None
        )
        return jar_embed(totals, top, you, enabled=await load_enabled(guild.id))

    async def _reset(
        self,
        guild: discord.Guild,
        actor: discord.abc.User,
        member: discord.Member | None,
    ) -> str:
        removed = await swearjar_service.reset(
            guild.id,
            actor_id=actor.id,
            user_id=member.id if member is not None else None,
        )
        who = member.mention if member is not None else "The jar"
        if member is not None:
            return f"{JAR_EMOJI} Emptied {who}'s tally ({removed:,} swears)."
        return f"{JAR_EMOJI} {who} is empty again ({removed:,} swears removed)."

    async def build_help_menu_view(
        self,
        interaction: discord.Interaction,
    ) -> tuple[discord.Embed, discord.ui.View]:
        """Help-menu / Community-hub navigation hook — the jar."""
        from views.base import HubView

        if interaction.guild is None:
            return (
                discord.Embed(
                    description="The swear jar is only available in a server."
                ),
                discord.ui.View(),
            )
        embed = await self._jar(interaction.guild, interaction.user.id)
        return embed, HubView(interaction.user)

    # ------------------------------------------------------------ slash

    swearjar_app = app_commands.Group(
        name="swearjar",
        description="The server's swear jar.",
        guild_only=True,
    )

    @swearjar_app.command(name="show", description="Show the swear jar.")
    @app_commands.describe(member="Whose count to show (default: yours).")
    async def show_slash(
        self,
        interaction: discord.Interaction,
        member: discord.Member | None = None,
    ) -> None:
        if interaction.guild is None:
            return
        embed = await self._jar(
            interaction.guild,
            (member or interaction.user).id,
        )
        await interaction.response.send_message(
            embed=embed,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @swearjar_app.command(
        name="reset", description="Empty the jar, or one member's tally."
    )
    @app_commands.describe(member="Only this member (default: the whole jar).")
    @app_perms_or_owner(manage_guild=True)
    async def reset_slash(
        self,
        interaction: discord.Interaction,
        member: discord.Member | None = None,
    ) -> None:
        if interaction.guild is None:
            return
        text = await self._reset(interaction.guild, interaction.user, member)
        await interaction.response.send_message(
            text,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    # ------------------------------------------------------------ prefix

    @commands.guild_only()
    @commands.group(name="swearjar", invoke_without_command=True)
    async def swearjar(
        self,
        ctx: commands.Context,
        member: discord.Member | None = None,
    ) -> None:
        """The swear jar: ``!swearjar [@member]``."""
        embed = await self._jar(ctx.guild, (member or ctx.author).id)
        await ctx.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())

    @swearjar.command(name="reset")  # type: ignore[arg-type]
    @perms_or_owner(manage_guild=True)
    async def swearjar_reset(
        self,
        ctx: commands.Context,
        member: discord.Member | None = None,
    ) -> None:
        """Empty the jar or one tally: ``!swearjar reset [@member]``."""
        text = await self._reset(ctx.guild, ctx.author, member)
        await ctx.send(text, allowed_mentions=discord.AllowedMentions.none())


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(SwearjarCog(bot))

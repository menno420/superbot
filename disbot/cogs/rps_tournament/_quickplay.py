"""RPS quick-play command body (S4.6).

``!rps`` (and the PvP shape ``!rps @user [bet]``) is a one-shot
view-spawning command — no tournament state, no cog state.  Extracted
from the cog so the cog file fits under the S4.6 size ceiling.

The cog command stub delegates here with just ``ctx``, ``target``, and
``bet``.
"""

from __future__ import annotations

import discord
from discord.ext import commands

from utils import db as global_db
from utils.rps_rules import (
    DEFAULT_VARIATION,
    find_variation,
    variation,
    variation_names,
)
from utils.ui_constants import GAME_COLOR
from views.base import send_panel
from views.games.menu_picture import put_above
from views.rps import _RpsPvpChallengeView, _RpsView


async def run_quickrps_command(
    ctx: commands.Context,
    target: discord.Member | None,
    bet: int | None,
    wanted: str | None = None,
) -> None:
    """Body of ``!rps [target] [bet] [variation]``; ``!rps`` alone opens the menu."""
    mode = DEFAULT_VARIATION
    if wanted:
        found = find_variation(wanted)
        if found is None:
            await ctx.send(
                f"There is no such variation. Choose from {variation_names()}."
            )
            return
        mode = found.key
    if target is None and bet is None:
        from views.games.rps_panel import RPSPanelView, build_rps_overview_embed

        panel, embed = RPSPanelView(ctx.author, mode), build_rps_overview_embed(mode)
        await put_above(panel, embed, "rps_tournament", ctx)
        await send_panel(ctx, embed=embed, view=panel)
        return
    bet = bet or 0
    if bet < 0:
        await ctx.send("Bet must be 0 or a positive number.", delete_after=5)
        return

    # PvP challenge
    if target and target != ctx.author:
        from services.member_menu import allows_challenges

        if not await allows_challenges(target.id, ctx.guild.id):
            await ctx.send(
                "This player isn't available for challenges.", delete_after=8
            )
            return
        if target.bot:
            await ctx.send("You can't challenge a bot to PvP.", delete_after=5)
            return
        if bet > 0:
            bal = await global_db.get_coins(ctx.author.id, ctx.guild.id)
            if bet > bal:
                await ctx.send("Not enough coins for that match.", delete_after=8)
                return
        bet_str = f"**{bet}** 🪙" if bet else "free play"
        view = _RpsPvpChallengeView(ctx.author, target, ctx.guild.id, bet, mode)  # type: ignore[arg-type]
        embed = discord.Embed(
            title="✂️ RPS Challenge!",
            description=(
                f"{ctx.author.mention} challenges {target.mention} to Rock Paper Scissors, "
                f"**{variation(mode).title}** ({bet_str}).\n{target.mention}, do you accept?"
            ),
            color=GAME_COLOR,
        )
        msg = await ctx.send(embed=embed, view=view)
        view.message = msg
        return

    # vs bot
    from views.games.rps_panel import build_rps_solo_embed

    if bet > 0:
        bal = await global_db.get_coins(ctx.author.id, ctx.guild.id)
        if bet > bal:
            await ctx.send("Not enough coins for that match.", delete_after=10)
            return
    view = _RpsView(ctx.author, ctx.guild.id, bet, mode)  # type: ignore[assignment, arg-type]
    msg = await ctx.send(embed=build_rps_solo_embed(bet, mode), view=view)
    view.message = msg

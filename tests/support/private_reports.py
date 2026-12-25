"""Read the result behind a prefix launcher for command rendering assertions."""

from unittest.mock import MagicMock

import discord

from views.private_panel import PrivateLauncher


async def opened_report(ctx) -> discord.Embed:
    sent = ctx.send.await_args
    assert sent.args == ("Only the person who ran the command can open this panel.",)
    assert set(sent.kwargs) == {"view"}
    launcher = sent.kwargs["view"]
    assert isinstance(launcher, PrivateLauncher)
    assert launcher.actor_id == ctx.author.id and launcher.guild_id == ctx.guild.id
    embed, view = await launcher.build(MagicMock(spec=discord.Interaction))
    assert view is None
    return embed

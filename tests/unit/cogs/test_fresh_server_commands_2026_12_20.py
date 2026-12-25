"""Regressions for the 2026-12-20 fresh-server test (batch 3: broken commands).

* ``!deathmatch`` with no opponent opens the Deathmatch panel instead of
  "An error occurred while processing the command."
* ``!help ticket add`` (the hint the missing-argument error prints) resolves
  the subcommand instead of "No command or category named …".
* The typed spellings the test tried exist: ``!economy``, ``!counting``,
  ``!wordchain``, ``!setup-status``.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest
from discord.ext import commands


# ------------------------------------------------------------------ deathmatch


@pytest.mark.asyncio
async def test_bare_deathmatch_opens_the_panel():
    from cogs.deathmatch_cog import Deathmatch
    from views.games.deathmatch_panel import DeathmatchPanelView

    cog = Deathmatch(MagicMock())
    ctx = MagicMock()
    ctx.author = MagicMock(spec=discord.Member)
    ctx.send = AsyncMock(return_value=MagicMock())
    ctx.command = MagicMock()

    await cog.challenge.callback(cog, ctx)  # no opponent

    ctx.send.assert_awaited_once()
    kwargs = ctx.send.await_args.kwargs
    assert isinstance(kwargs["view"], DeathmatchPanelView)
    assert kwargs["embed"] is not None
    ctx.command.reset_cooldown.assert_called_once_with(ctx)


def test_deathmatch_opponent_is_optional():
    from cogs.deathmatch_cog import Deathmatch

    param = Deathmatch.challenge.clean_params["opponent"]
    assert param.required is False


# ------------------------------------------------------------- help subcommand


def _bot_with_ticket_group() -> commands.Bot:
    bot = commands.Bot(command_prefix="!", intents=discord.Intents.none())

    @commands.group(name="ticket", invoke_without_command=True)
    async def ticket(ctx):
        """Ticket commands."""

    @ticket.command(name="add")
    async def ticket_add(ctx, member: discord.Member):
        """Add a member to this ticket."""

    @commands.command(name="add")
    async def other_add(ctx):
        """An unrelated top-level add."""

    bot.add_command(ticket)
    bot.add_command(other_add)
    return bot


def test_help_route_keeps_the_qualified_subcommand_name():
    from cogs.help.route import resolve_route

    route = resolve_route("ticket add", bot=_bot_with_ticket_group())
    assert route.kind == "command"
    assert route.target == "ticket add"


def test_help_route_tolerates_extra_spaces():
    from cogs.help.route import resolve_route

    route = resolve_route("ticket   add", bot=_bot_with_ticket_group())
    assert route.target == "ticket add"


@pytest.mark.asyncio
async def test_help_opens_the_subcommand_card_not_not_found():
    from cogs.help.route import open_route, resolve_route

    bot = _bot_with_ticket_group()
    route = resolve_route("ticket add", bot=bot)
    opener = SimpleNamespace(client=bot)
    projection = MagicMock()
    with patch("cogs.help.route.is_command_displayable", return_value=True):
        embed, view = await open_route(route, opener, projection=projection)
    assert view is None
    assert "ticket add" in embed.title
    usage = next(f.value for f in embed.fields if f.name == "Usage")
    assert usage.startswith("`!ticket add")
    assert "member" in usage


# ----------------------------------------------------------- typed spellings


@pytest.mark.parametrize(
    ("module", "attr", "alias"),
    [
        ("cogs.economy_cog", "economy_menu", "economy"),
        ("cogs.counting_cog", "counting_menu", "counting"),
        ("cogs.chain_cog", "chain_menu", "wordchain"),
        ("cogs.setup_cog", "setup_status_prefix", "setup-status"),
    ],
)
def test_typed_spelling_exists(module, attr, alias):
    import importlib

    mod = importlib.import_module(module)
    cog_cls = next(
        v
        for v in vars(mod).values()
        if isinstance(v, type) and issubclass(v, commands.Cog) and hasattr(v, attr)
    )
    cmd = getattr(cog_cls, attr)
    assert alias in cmd.aliases


@pytest.mark.asyncio
async def test_prefix_setup_status_keeps_status_and_channel_links_private():
    from cogs.setup_cog import SetupCog

    cog = SetupCog(MagicMock())
    ctx = MagicMock()
    ctx.author = MagicMock(spec=discord.Member)
    ctx.guild = MagicMock()
    ctx.send = AsyncMock()
    with patch(
        "cogs.setup_cog._setup_status_reply",
        new=AsyncMock(return_value=("📋 Setup status posted in <#1>.", None)),
    ) as reply:
        await cog.setup_status_prefix.callback(cog, ctx)
    reply.assert_not_awaited()
    ctx.send.assert_awaited_once()
    assert "/setup-status" in ctx.send.await_args.args[0]
    assert "<#" not in ctx.send.await_args.args[0]
    assert "embed" not in ctx.send.await_args.kwargs

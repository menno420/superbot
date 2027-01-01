"""Adventures — ``!adventure`` / ``/adventure``.

The cog connects the parts: it opens the menu, gives presses to
:mod:`views.adventure.presses`, and runs the clock that ends turns and repaints
messages that are behind. The rules are in :mod:`services.adventure`, the rows
in :mod:`services.adventure_service`. Nothing about a running adventure lives in
this process, so a restart needs no recovery of its own: the clock does it.
"""

from __future__ import annotations

import asyncio
import logging

import discord
from discord import app_commands
from discord.ext import commands

from core.runtime import interaction_router, session_manager, tasks
from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from core.runtime.permission_checks import admin_or_owner, app_admin_or_owner
from services import adventure_service
from services.adventure import places
from services.world_registry import WorldEntry, register_world_entry
from utils.discord_retry import DISCORD_ERRORS
from views.adventure.menu import AdventureHomeView, home_embed
from views.adventure.modes import open_modes
from views.adventure.painter import Painter
from views.adventure.presses import handle_press
from views.adventure.render import ADVENTURE_EMOJI, PREFIX
from views.base import send_panel
from views.games.menu_picture import put_above
from views.navigation import help_nav_attachments, help_nav_send_kwargs

logger = logging.getLogger("bot.cogs.adventure")

_CLOCK_SECONDS = 10


class AdventureCog(commands.Cog):
    """Open the adventure menu and keep the adventures going."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.painter = Painter(bot)
        self._is_awake = False

    async def cog_load(self) -> None:
        from cogs.adventure.schemas import register_schemas

        register_schemas()
        interaction_router.register(PREFIX, self._on_press)
        _register_world()
        # A reload while connected gets no new on_ready.
        if self.bot.is_ready():
            self._wake_up()

    def cog_unload(self) -> None:
        tasks.cancel_by_prefix("adventure:")

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if not self._is_awake:
            self._wake_up()

    def _wake_up(self) -> None:
        self._is_awake = True
        tasks.spawn("adventure:clock", self._clock())
        tasks.spawn("adventure:places", self._find_places())

    async def _find_places(self) -> None:
        """An adventure from before channel modes may be in a thread: note its channel."""
        for channel_id in await adventure_service.places_to_find():
            channel = self.bot.get_channel(channel_id)
            if channel is None:
                try:
                    channel = await self.bot.fetch_channel(channel_id)
                except discord.NotFound:
                    pass  # gone: nobody can play there
                except DISCORD_ERRORS:
                    continue  # the next start tries again
            place = places.place_id(channel) or channel_id
            await adventure_service.found_place(channel_id, place)

    @commands.Cog.listener()
    async def on_raw_member_remove(
        self,
        payload: discord.RawMemberRemoveEvent,
    ) -> None:
        """A turn does not wait for somebody who left the server."""
        for adventure_id in await adventure_service.member_left_server(
            payload.guild_id,
            payload.user.id,
        ):
            await self.painter.paint(adventure_id)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        """A deleted channel needs no mode of its own."""
        await places.forget(channel.guild.id, channel.id)

    async def _on_press(
        self,
        interaction: discord.Interaction,
        action: str,
        _session: session_manager.Session | None,
        _request_id: str,
    ) -> None:
        await handle_press(self.painter, interaction, action)

    # --------------------------------------------------------------- the clock

    async def _clock(self) -> None:
        while True:
            try:
                await self.look_around()
            except Exception:  # noqa: BLE001 — one bad moment must not stop the clock
                logger.exception("adventure: the clock missed a beat")
            await asyncio.sleep(_CLOCK_SECONDS)

    async def look_around(self) -> None:
        """End what is over time, and repaint what is behind."""
        for adventure_id, guild_id, is_due in await adventure_service.needs_attention():
            if not self.painter.guild_available(guild_id):
                continue  # Discord is away; nobody could have pressed
            try:
                if is_due:
                    await adventure_service.time_is_up(adventure_id)
                await self.painter.paint(adventure_id)
            except Exception:  # noqa: BLE001 — the other adventures go on
                logger.exception("adventure: #%s has a problem", adventure_id)

    # ------------------------------------------------------------ the commands

    async def build_help_menu_view(
        self,
        interaction: discord.Interaction,
    ) -> tuple[discord.Embed, discord.ui.View]:
        """Help-menu direct-navigation hook (returns the adventure menu)."""
        return home_embed(), AdventureHomeView(interaction.user)

    @commands.guild_only()
    @commands.command(name="adventure", aliases=["adventures"])
    async def adventure(self, ctx: commands.Context) -> None:
        """Open the adventure menu."""
        embed, view = home_embed(), AdventureHomeView(ctx.author)
        await put_above(view, embed, "adventure", ctx)
        await send_panel(ctx, embed=embed, view=view)

    @app_commands.command(
        name="adventure",
        description="Play a story together, or alone.",
    )
    @app_commands.guild_only()
    async def adventure_slash(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction, ephemeral=True):
            return
        embed, view = home_embed(), AdventureHomeView(interaction.user)
        await put_above(view, embed, "adventure", interaction)
        view.message = await safe_followup(
            interaction,
            embed=embed,
            view=view,
            ephemeral=True,
            **help_nav_send_kwargs(view),
        )

    @commands.guild_only()
    @admin_or_owner()
    @commands.command(name="adventuremode", aliases=["storymode"])
    async def adventure_mode(self, ctx: commands.Context) -> None:
        """Choose how rough adventure stories and pictures may get."""
        embed, view = await open_modes(ctx.author, ctx.guild, ctx.channel)
        await send_panel(ctx, embed=embed, view=view)

    @app_commands.command(
        name="adventuremode",
        description="Choose how rough adventure stories and pictures may get.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_admin_or_owner()
    async def adventure_mode_slash(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction, ephemeral=True):
            return
        embed, view = await open_modes(
            interaction.user, interaction.guild, interaction.channel
        )
        view.message = await safe_followup(
            interaction, embed=embed, view=view, ephemeral=True
        )


def _register_world() -> None:
    """Dock the adventures into the Explore hub (idempotent)."""

    async def _open(interaction: discord.Interaction, _view: discord.ui.View) -> None:
        home = AdventureHomeView(interaction.user)
        home.message = interaction.message
        embed = home_embed()
        await put_above(home, embed, "adventure", interaction)
        await safe_edit(
            interaction,
            embed=embed,
            view=home,
            attachments=help_nav_attachments(home),
        )

    register_world_entry(
        WorldEntry(
            key="adventure",
            label="Adventure",
            emoji=ADVENTURE_EMOJI,
            description="Play a story together, or alone.",
            opener=_open,
            order=50,
        ),
    )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(AdventureCog(bot))

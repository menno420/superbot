"""Automod cog — wires the automod message-pipeline stage + operator status.

automod v1 (owner decision Q-0108): the automated message-filter layer beneath
manual moderation.  This cog is glue only — the detection engine lives in
``services.automod_service`` and the action orchestration in
``cogs.automod.listener``.  Like ``cogs.cleanup_cog`` (its twin in the auto-mod
tier), it registers a :class:`~core.runtime.message_pipeline.MessageStage` in
``cog_load`` and the :class:`SubsystemSchema` so the rules are operator-editable
through the existing ``!settings`` widget.

``!automod`` opens the panel (``views.moderation.filters_panel``): every filter for the
server and for each channel.  The numbers and lists are in ``!settings`` → Automod.
"""

from __future__ import annotations

import logging

import discord
from discord.ext import commands

from cogs.automod.listener import process_message
from core.runtime.message_pipeline import MessagePipelineContext, StageResult
from core.runtime.permission_checks import perms_or_owner
from views.moderation.filters_panel import FiltersPanel
from views.private_panel import launch_private

logger = logging.getLogger("bot.cogs.automod")

AUTOMOD_STAGE_NAME = "automod"
# Auto-mod tier — runs first within the tier (before cleanup=10) so an obvious
# spam/invite burst is removed before the word filter / counting / chain see it.
# See the canonical stage-order table in core/runtime/message_pipeline.py.
AUTOMOD_STAGE_ORDER = 5


class AutomodStage:
    """Message-pipeline stage that applies the per-guild automod policy.

    Auto-mod tier (order=5).  Short-circuits the pipeline on a deletion so
    downstream reward/conversational stages skip a removed message.  Stateless
    across guilds — the per-guild policy is loaded per message and the spam
    sliding-window lives in ``services.automod_service`` (process-local).
    """

    name = AUTOMOD_STAGE_NAME
    order = AUTOMOD_STAGE_ORDER

    async def process(self, ctx: MessagePipelineContext) -> StageResult:
        return await process_message(ctx.bot, ctx.message)

    async def process_edit(self, ctx: MessagePipelineContext) -> StageResult:
        return await process_message(ctx.bot, ctx.message, edited=True)


class Automod(commands.Cog):
    """Automated message-filter layer (spam · cross-channel spam · duplicate
    content · invites · caps · mass mentions).
    """

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def cog_load(self) -> None:
        from cogs.automod.schemas import register_schemas
        from core.runtime import message_pipeline

        register_schemas()  # declares the Automod settings group.
        message_pipeline.register(AutomodStage())

    async def cog_unload(self) -> None:
        from core.runtime import message_pipeline

        message_pipeline.unregister(AUTOMOD_STAGE_NAME)

    @commands.command(
        name="automod",
        help="See and choose which automatic filters work in each channel.",
        extras={"classification": "primary_entrypoint"},
    )
    @commands.guild_only()
    @perms_or_owner(manage_guild=True)
    async def automod_status(self, ctx: commands.Context) -> None:
        """Open the panel with the automatic filters (manage-guild only)."""
        await launch_private(ctx, self.build_help_menu_view, permission="manage_guild")

    async def build_help_menu_view(
        self,
        interaction: discord.Interaction,
    ) -> tuple[discord.Embed, discord.ui.View]:
        """The panel behind ``!automod`` and Help: every filter, for every channel."""
        panel = await FiltersPanel.create(interaction.user, interaction.guild)
        return panel.build_embed(), panel


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Automod(bot))

"""AI Platform cog — Module 2 of the AI/BTD6 plan.

Provides read-only diagnostics for the AI gateway. Owns no provider
logic; all source-of-truth lives under :mod:`core.runtime.ai` and
:mod:`services.ai_gateway`. Commands consume
:mod:`services.ai_diagnostics_service` and surface the gateway's
state without ever invoking a provider.

The cog matches the standard SuperBot admin-tier shape: a prefix
``@commands.command`` family gated by ``admin_or_owner()`` (administrator
**or** the platform owner, Q-0212) and a parallel ``app_commands`` family
with the same gating via ``app_admin_or_owner()``. The
``aimenu`` entry point opens the persistent panel (see
:mod:`views.ai.panel`).
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from core.runtime.ai.contracts import AITask
from core.runtime.interaction_helpers import safe_defer, safe_edit
from core.runtime.permission_checks import admin_or_owner, app_admin_or_owner
from views.ai.diagnostic_embeds import (
    build_diagnostics_embed,
    build_providers_embed,
    build_routing_embed,
    build_status_embed,
)
from views.ai.panel import _format_audit_row as _format_audit_row
from views.ai.panel import _relative_time as _relative_time
from views.ai.panel import ai_home, build_denials_embed
from views.private_panel import launch_private

logger = logging.getLogger("bot")


_READINESS_STATUS_EMOJI: dict[str, str] = {
    "ok": "✅",
    "info": "ℹ️",
    "warn": "⚠️",
    "error": "❌",
    "skipped": "⏭️",
}


def build_readiness_embed(
    report: object,
) -> discord.Embed:
    """Render an :class:`AIReadinessReport` as a Discord embed.

    Kept module-level (rather than a method on the cog) so the panel
    button handler and tests can build the same embed without spinning
    up a cog instance. Accepts ``object`` to avoid a top-level import of
    the readiness service (it imports discord transitively at runtime).
    """
    summary = getattr(report, "summary", "—")
    findings = getattr(report, "findings", ())
    channel_id = getattr(report, "channel_id", None)
    color = (
        discord.Color.green()
        if all(getattr(f, "status", "") in ("ok", "info") for f in findings)
        else discord.Color.orange()
    )
    if any(getattr(f, "status", "") == "error" for f in findings):
        color = discord.Color.red()
    title = "AI Readiness"
    if channel_id is not None:
        title += f" — <#{channel_id}>"
    embed = discord.Embed(
        title=title,
        description=summary,
        color=color,
    )
    for finding in findings:
        name = getattr(finding, "name", "?")
        status = getattr(finding, "status", "?")
        detail = getattr(finding, "detail", "")
        emoji = _READINESS_STATUS_EMOJI.get(status, "•")
        embed.add_field(
            name=f"{emoji} {name}",
            value=detail or "—",
            inline=False,
        )
    return embed


async def _attach_readiness_summary(
    embed: discord.Embed,
    guild: discord.Guild,
    bot: commands.Bot,
) -> None:
    """Best-effort: add this server's reply provider and readiness to ``embed``.

    Failures are silent — ``!ai readiness`` is the diagnostic surface.
    One effective provider with its origin leads (2026-12-21 re-test).
    """
    try:
        from services import ai_readiness_service

        report = await ai_readiness_service.scan(guild.id, bot=bot)
    except Exception:
        logger.debug(
            "ai_cog: readiness summary fetch failed for guild=%d",
            guild.id,
            exc_info=True,
        )
        return
    line = await ai_readiness_service.reply_provider_line(guild.id)
    if line:
        embed.insert_field_at(1, name="Replies here use", value=line, inline=False)
    embed.add_field(name="Readiness", value=report.summary, inline=False)


async def _build_ai_settings_panel(
    author: discord.abc.User,
    guild_id: int | None,
) -> tuple[discord.Embed, discord.ui.View]:
    """Build the (embed, view) pair for the AI Platform settings panel.

    Reuses :func:`views.settings.subsystem_view.build_subsystem_embed`
    and :class:`SubsystemSettingsView` so the dedicated ``!ai settings``
    entry point renders identically to opening AI via the global
    ``!settings`` hub.
    """
    from views.settings.subsystem_view import (
        SubsystemSettingsView,
        build_subsystem_embed,
    )

    # build_subsystem_embed only reads .guild_id from its first arg.
    shim = SimpleNamespace(guild_id=guild_id)
    embed = await build_subsystem_embed(shim, "ai")  # type: ignore[arg-type]
    view = SubsystemSettingsView(author, "ai")
    return embed, view


async def _send_admin_snapshot(
    interaction: discord.Interaction,
    embed: discord.Embed,
    view: discord.ui.View | None = None,
) -> None:
    """The command check predates any policy, readiness or audit queries."""
    from core.runtime.guild_resources import resolve_member
    from core.runtime.permission_checks import member_has_admin_or_owner

    guild = interaction.guild
    member = resolve_member(guild, interaction.user.id) if guild else None
    if member is None or not member_has_admin_or_owner(member):
        await interaction.response.send_message(
            "Could not verify access. Run the command again.", ephemeral=True
        )
        return
    if view is None:
        await interaction.response.send_message(embed=embed, ephemeral=True)
    else:
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


# ---------------------------------------------------------------------------
# Cog
# ---------------------------------------------------------------------------


class AICog(commands.Cog):
    """AI Platform surface — diagnostics (Module 2) + M1 settings host."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.Cog.listener()
    async def on_raw_message_delete(
        self, payload: discord.RawMessageDeleteEvent
    ) -> None:
        from services import ai_conversation_service

        if payload.guild_id:
            ai_conversation_service.invalidate(
                payload.guild_id, payload.channel_id, {payload.message_id}
            )

    @commands.Cog.listener()
    async def on_raw_bulk_message_delete(
        self, payload: discord.RawBulkMessageDeleteEvent
    ) -> None:
        from services import ai_conversation_service

        if payload.guild_id:
            ai_conversation_service.invalidate(
                payload.guild_id, payload.channel_id, payload.message_ids
            )

    @commands.Cog.listener()
    async def on_raw_message_edit(self, payload: discord.RawMessageUpdateEvent) -> None:
        from services import ai_conversation_service

        if payload.guild_id and (
            "content" in payload.data or "attachments" in payload.data
        ):
            ai_conversation_service.invalidate(
                payload.guild_id, payload.channel_id, {payload.message_id}
            )

    async def cog_load(self) -> None:
        # Register the AI SubsystemSchema so the auto-dispatched
        # settings UI renders the AI section for free. Idempotent —
        # the underlying registry replaces on re-registration with a
        # DEBUG log entry.
        from cogs.ai.schemas import register_schemas

        register_schemas()

        # M2: install the central natural-language stage at order 70
        # so it runs before the legacy BTD6 stage (order 80) and
        # before any future passive responder. Registering through
        # message_pipeline.register dedupes by name, so reloading
        # the cog stays clean.
        from core.runtime import message_pipeline
        from core.runtime.ai.natural_language_stage import get_stage

        message_pipeline.register(get_stage())

        # Claim the "ai" prefix on the interaction router so button
        # clicks from views.ai.panel.AIPanelView don't emit
        # "Unhandled interaction prefix 'ai'" warnings. The View's own
        # @discord.ui.button callbacks remain the primary dispatcher;
        # the router handler is a safety net that bails when
        # interaction.response.is_done() is true.
        #
        # interaction_router has no unregister() API; registrations are
        # process-lifetime. The guard below makes cog_load idempotent so
        # repeated reloads do not trigger spurious overwrite WARNINGs
        # and do not silently replace a handler set by another path.
        from core.runtime import interaction_router
        from views.ai.panel import AI_ROUTER_PREFIX, handle_ai_interaction

        existing = interaction_router._handlers.get(AI_ROUTER_PREFIX)
        if existing is handle_ai_interaction:
            pass  # already registered to the correct handler; skip
        elif existing is not None:
            logger.warning(
                "AICog.cog_load: replacing unexpected handler for "
                "interaction-router prefix %r",
                AI_ROUTER_PREFIX,
            )
            interaction_router.register(AI_ROUTER_PREFIX, handle_ai_interaction)
        else:
            interaction_router.register(AI_ROUTER_PREFIX, handle_ai_interaction)

        # Register response renderers. Idempotent — register() replaces
        # silently so repeated cog_load() is safe. VIDEO_QA is plain-text in M1.
        # BTD6 answers deliberately use the plain-text path (the model's
        # guard-verified prose), not an embed: a deterministic verified-data
        # embed was tried (#468) but surfaced raw grounding noise (live
        # challenge/CT rows) on price/stats answers, so it was reverted in
        # favour of clean prose.
        from core.runtime.ai import response_renderer_registry
        from views import youtube_renderers

        response_renderer_registry.register(
            AITask.VIDEO_DESCRIBE,
            youtube_renderers.render_describe,
        )
        response_renderer_registry.register(
            AITask.VIDEO_COMPARE,
            youtube_renderers.render_compare,
        )

        from core.events import bus
        from views.ai.image_generation import on_picture_requested
        from views.ai.offers import on_offer_requested

        bus.off("ai.picture_requested", on_picture_requested)  # a reload adds no second
        bus.on("ai.picture_requested", on_picture_requested)
        bus.off("ai.offer_requested", on_offer_requested)
        bus.on("ai.offer_requested", on_offer_requested)

    async def cog_unload(self) -> None:
        from core.runtime import message_pipeline
        from core.runtime.ai.natural_language_stage import STAGE_NAME

        message_pipeline.unregister(STAGE_NAME)

        from core.events import bus
        from views.ai.image_generation import on_picture_requested
        from views.ai.offers import on_offer_requested

        bus.off("ai.picture_requested", on_picture_requested)
        bus.off("ai.offer_requested", on_offer_requested)

        # interaction_router exposes no unregister() API — the module-level
        # _handlers dict holds registrations for the lifetime of the
        # process by design. We cannot remove the "ai" prefix here. The
        # handler reference remains valid because it dispatches to
        # module-level build_* functions that stay importable. On reload,
        # cog_load's idempotency guard detects that the handler is already
        # handle_ai_interaction and skips re-registration.

    # ------------------------------------------------------------------
    # Prefix commands — `!ai`, `!ai status`, `!ai diagnostics`, ...
    # ------------------------------------------------------------------

    @commands.group(name="ai", invoke_without_command=True)
    @admin_or_owner()
    async def ai_group(self, ctx: commands.Context) -> None:
        """Open the AI Platform panel."""
        await launch_private(ctx, self.build_help_menu_view)

    @ai_group.command(name="status")  # type: ignore[arg-type]
    @admin_or_owner()
    async def ai_status(self, ctx: commands.Context) -> None:
        async def build(interaction: discord.Interaction) -> tuple[discord.Embed, None]:
            embed = build_status_embed()
            if interaction.guild is not None:
                await _attach_readiness_summary(embed, interaction.guild, self.bot)
            return embed, None

        await launch_private(ctx, build)

    @ai_group.command(name="readiness")  # type: ignore[arg-type]
    @admin_or_owner()
    async def ai_readiness(
        self,
        ctx: commands.Context,
        channel: discord.TextChannel | None = None,
    ) -> None:
        """Run the full AI readiness chain check.

        Probes provider configuration, the master switch, NL baseline /
        scoped overrides, the resolver decision for ``channel`` (defaults
        to the current channel), bot permissions, memory status, and
        recent audit denials. Read-only — no provider call.
        """
        if not ctx.guild:
            await ctx.send("This command requires a guild context.")
            return

        async def build(interaction: discord.Interaction) -> tuple[discord.Embed, None]:
            from services import ai_readiness_service

            # ``interaction.channel`` types as a union that includes DM / Group channels
            # which lack the readiness service's expected attributes — and the
            # service narrows by isinstance anyway. Pass through as Any.
            target_channel: Any = (
                channel if channel is not None else interaction.channel
            )
            report = await ai_readiness_service.scan(
                interaction.guild_id,
                bot=self.bot,
                channel=target_channel,
            )
            return build_readiness_embed(report), None

        await launch_private(ctx, build)

    @ai_group.command(name="settings")  # type: ignore[arg-type]
    @admin_or_owner()
    async def ai_settings(self, ctx: commands.Context) -> None:
        """Open the AI Platform settings panel directly."""

        async def build(
            interaction: discord.Interaction,
        ) -> tuple[discord.Embed, discord.ui.View]:
            return await _build_ai_settings_panel(
                interaction.user, interaction.guild_id
            )

        await launch_private(ctx, build)

    @ai_group.command(name="why-no-response")  # type: ignore[arg-type]
    @admin_or_owner()
    async def ai_why_no_response(
        self,
        ctx: commands.Context,
        limit: int = 10,
    ) -> None:
        """Show the most recent denials / skips for this guild."""
        if not ctx.guild:
            await ctx.send("This command requires a guild context.")
            return

        async def build(interaction: discord.Interaction) -> tuple[discord.Embed, None]:
            from services import ai_decision_audit_service

            rows = await ai_decision_audit_service.query(
                interaction.guild_id,
                limit=max(1, min(50, int(limit))),
            )
            return build_denials_embed(rows), None

        await launch_private(ctx, build)

    @ai_group.command(name="policy")  # type: ignore[arg-type]
    @admin_or_owner()
    async def ai_policy(
        self,
        ctx: commands.Context,
        channel: discord.TextChannel | None = None,
    ) -> None:
        """Show the effective AI policy for a channel (dry-run resolver).

        With no argument, dry-runs against the current channel; with
        ``#channel`` dry-runs against the named one. The embed renders
        the precedence trace produced by
        :func:`ai_natural_language_policy.resolve(dry_run=True)` so
        operators can see exactly which scope won.
        """
        if not ctx.guild:
            await ctx.send("This command requires a guild context.")
            return
        target_channel = channel if channel is not None else ctx.channel
        if not isinstance(target_channel, discord.TextChannel):
            await ctx.send(
                "This command needs a text-channel context. Pass `#channel`"
                " or run it from a regular text channel.",
            )
            return

        async def build(interaction: discord.Interaction) -> tuple[discord.Embed, None]:
            from services import ai_config_projection_service
            from views.ai.policy.preview_view import build_effective_policy_embed

            snapshot = await ai_config_projection_service.build_snapshot(
                interaction.guild_id
            )
            embed = await build_effective_policy_embed(
                guild=interaction.guild,
                member=interaction.user,
                channel=target_channel,
                snapshot=snapshot,
                title="AI Effective Policy",
            )
            return embed, None

        await launch_private(ctx, build)

    @ai_group.command(name="diagnostics")  # type: ignore[arg-type]
    @admin_or_owner()
    async def ai_diagnostics(self, ctx: commands.Context) -> None:
        async def build(interaction: discord.Interaction) -> tuple[discord.Embed, None]:
            return build_diagnostics_embed(), None

        await launch_private(ctx, build)

    @ai_group.command(name="providers")  # type: ignore[arg-type]
    @admin_or_owner()
    async def ai_providers(self, ctx: commands.Context) -> None:
        async def build(interaction: discord.Interaction) -> tuple[discord.Embed, None]:
            return build_providers_embed(), None

        await launch_private(ctx, build)

    @ai_group.command(name="routing")  # type: ignore[arg-type]
    @admin_or_owner()
    async def ai_routing(
        self,
        ctx: commands.Context,
        task: str | None = None,
    ) -> None:
        async def build(interaction: discord.Interaction) -> tuple[discord.Embed, None]:
            return build_routing_embed(task), None

        await launch_private(ctx, build)

    @commands.command(name="aimenu")
    @admin_or_owner()
    async def aimenu(self, ctx: commands.Context) -> None:
        """Open the AI Platform panel (alias for ``!ai``)."""
        await launch_private(ctx, self.build_help_menu_view)

    @ai_group.command(name="forget")  # type: ignore[arg-type]
    @admin_or_owner()
    async def ai_forget(self, ctx: commands.Context) -> None:
        """Flush the chat-memory cache for THIS channel.

        Drops every cached turn for the current (guild, channel)
        pair. Bot restart drops the entire cache; this command is the
        on-demand equivalent for a single channel.
        """
        if not ctx.guild:
            await ctx.send("This command requires a guild context.")
            return
        from services import ai_memory_service

        # ``ctx.channel`` types as a union that includes DM / Group
        # channels (which lack ``.mention``); use the explicit
        # ``<#id>`` form so mypy on py3.10 is happy and the output
        # matches the slash twin's format.
        channel_id = ctx.channel.id
        dropped = await ai_memory_service.forget_channel(
            ctx.guild.id,
            channel_id,
            at=ctx.message.created_at,
        )
        if dropped:
            await ctx.send(f"✅ Cleared chat memory for <#{channel_id}>.")
        else:
            await ctx.send(f"No chat memory cached for <#{channel_id}>.")

    @ai_group.command(name="support-report")  # type: ignore[arg-type]
    @admin_or_owner()
    async def ai_support_report(self, ctx: commands.Context) -> None:
        """Render a copy-pasteable support report from recent audit (PR-H).

        No outbound delivery — the operator copies the rendered code
        block into whatever support channel they use.
        """
        if not ctx.guild:
            await ctx.send("This command requires a guild context.")
            return

        async def build(interaction: discord.Interaction) -> tuple[discord.Embed, None]:
            from views.ai.support_report import build_support_report_embed

            bot_user_id = getattr(self.bot.user, "id", None) if self.bot.user else None
            embed = await build_support_report_embed(
                guild_id=interaction.guild_id,
                bot_user_id=bot_user_id,
            )
            return embed, None

        await launch_private(ctx, build)

    # ------------------------------------------------------------------
    # App commands (slash). Mirror the prefix group, admin-gated.
    # ------------------------------------------------------------------

    ai_app_group = app_commands.Group(
        name="ai",
        description="AI Platform diagnostics (administrator only).",
        default_permissions=discord.Permissions(administrator=True),
    )

    imagine_app_group = app_commands.Group(
        name="imagine",
        description="Generate an image using Quick or Quality.",
        guild_only=True,
    )

    @imagine_app_group.command(
        name="quick", description="Generate a quick FLUX.1 Schnell image."
    )
    @app_commands.describe(
        prompt="Describe the image. Cloudflare generates it; OpenAI checks safety."
    )
    async def imagine_quick(
        self,
        interaction: discord.Interaction,
        prompt: app_commands.Range[str, 1, 2048],
    ) -> None:
        from services.ai_gateway import ImageProfile
        from views.ai.image_generation import submit_image

        await submit_image(interaction, ImageProfile.QUICK, prompt)

    @imagine_app_group.command(
        name="quality", description="Generate a FLUX.2 Klein quality image."
    )
    @app_commands.describe(
        prompt="Describe the image. Cloudflare generates it; OpenAI checks safety."
    )
    async def imagine_quality(
        self,
        interaction: discord.Interaction,
        prompt: app_commands.Range[str, 1, 2048],
    ) -> None:
        from services.ai_gateway import ImageProfile
        from views.ai.image_generation import submit_image

        await submit_image(interaction, ImageProfile.QUALITY, prompt)

    @imagine_app_group.command(
        name="usage", description="Check your own image allowance for today."
    )
    async def imagine_usage(self, interaction: discord.Interaction) -> None:
        from views.ai.usage import open_member_usage

        await open_member_usage(interaction)

    @ai_app_group.command(
        name="usage",
        description="Bot owner only. View usage, calls and image capacity.",
    )
    @app_admin_or_owner()
    async def ai_usage_slash(self, interaction: discord.Interaction) -> None:
        from views.ai.usage import open_usage

        await open_usage(interaction)

    @ai_app_group.command(name="status", description="AI gateway status summary.")
    @app_admin_or_owner()
    async def ai_status_slash(self, interaction: discord.Interaction) -> None:
        embed = build_status_embed()
        if interaction.guild is not None:
            await _attach_readiness_summary(embed, interaction.guild, self.bot)
        await _send_admin_snapshot(interaction, embed)

    @ai_app_group.command(
        name="readiness",
        description="Run the AI readiness chain check (provider, policy, perms, memory).",
    )
    @app_commands.describe(channel="The channel to look at (default: here).")
    @app_admin_or_owner()
    async def ai_readiness_slash(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel | None = None,
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                "This command requires a guild context.",
                ephemeral=True,
            )
            return
        from services import ai_readiness_service

        # ``interaction.channel`` types as a wide channel union the
        # readiness service narrows by isinstance. Pass through as Any.
        target_channel: Any = channel if channel is not None else interaction.channel
        report = await ai_readiness_service.scan(
            interaction.guild.id,
            bot=self.bot,
            channel=target_channel,
        )
        await _send_admin_snapshot(interaction, build_readiness_embed(report))

    @ai_app_group.command(
        name="diagnostics",
        description="Full AI gateway diagnostics snapshot.",
    )
    @app_admin_or_owner()
    async def ai_diagnostics_slash(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(
            embed=build_diagnostics_embed(),
            ephemeral=True,
        )

    @ai_app_group.command(
        name="providers",
        description="List configured AI providers.",
    )
    @app_admin_or_owner()
    async def ai_providers_slash(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(
            embed=build_providers_embed(),
            ephemeral=True,
        )

    @ai_app_group.command(
        name="routing",
        description="Show the routing table for AI tasks.",
    )
    @app_commands.describe(task="Only this job (default: all of them).")
    @app_admin_or_owner()
    async def ai_routing_slash(
        self,
        interaction: discord.Interaction,
        task: str | None = None,
    ) -> None:
        await interaction.response.send_message(
            embed=build_routing_embed(task),
            ephemeral=True,
        )

    @ai_app_group.command(
        name="forget",
        description="Flush the chat-memory cache for this channel.",
    )
    @app_admin_or_owner()
    async def ai_forget_slash(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or interaction.channel is None:
            await interaction.response.send_message(
                "This command requires a guild + channel context.",
                ephemeral=True,
            )
            return
        from services import ai_memory_service

        dropped = await ai_memory_service.forget_channel(
            interaction.guild.id,
            interaction.channel.id,
            at=interaction.created_at,
        )
        if dropped:
            await interaction.response.send_message(
                f"✅ Cleared chat memory for <#{interaction.channel.id}>.",
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                f"No chat memory cached for <#{interaction.channel.id}>.",
                ephemeral=True,
            )

    @ai_app_group.command(
        name="support-report",
        description="Render a copy-paste AI support report (no delivery).",
    )
    @app_admin_or_owner()
    async def ai_support_report_slash(
        self,
        interaction: discord.Interaction,
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                "This command requires a guild context.",
                ephemeral=True,
            )
            return
        from views.ai.support_report import build_support_report_embed

        bot_user_id = getattr(self.bot.user, "id", None) if self.bot.user else None
        embed = await build_support_report_embed(
            guild_id=interaction.guild.id,
            bot_user_id=bot_user_id,
        )
        await _send_admin_snapshot(interaction, embed)

    @ai_app_group.command(
        name="policy",
        description=("Show the effective AI policy for a channel (dry-run resolver)."),
    )
    @app_commands.describe(channel="The channel to look at (default: here).")
    @app_admin_or_owner()
    async def ai_policy_slash(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel | None = None,
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                "This command requires a guild context.",
                ephemeral=True,
            )
            return
        target_channel = channel if channel is not None else interaction.channel
        if not isinstance(target_channel, discord.TextChannel):
            await interaction.response.send_message(
                "This command needs a text-channel context. Pass `channel:`"
                " or run it from a regular text channel.",
                ephemeral=True,
            )
            return
        from services import ai_config_projection_service
        from views.ai.policy.preview_view import build_effective_policy_embed

        snapshot = await ai_config_projection_service.build_snapshot(
            interaction.guild.id,
        )
        embed = await build_effective_policy_embed(
            guild=interaction.guild,
            member=interaction.user,
            channel=target_channel,
            snapshot=snapshot,
            title="AI Effective Policy",
        )
        await _send_admin_snapshot(interaction, embed)

    @ai_app_group.command(
        name="settings",
        description="Open the AI Platform settings panel.",
    )
    @app_admin_or_owner()
    async def ai_settings_slash(self, interaction: discord.Interaction) -> None:
        embed, view = await _build_ai_settings_panel(
            interaction.user,
            interaction.guild_id,
        )
        await _send_admin_snapshot(interaction, embed, view)

    @app_commands.command(
        name="aimenu",
        description="Open the AI Platform panel (administrator only).",
    )
    @app_commands.default_permissions(administrator=True)
    @app_admin_or_owner()
    async def aimenu_slash(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction, ephemeral=True):
            return
        embed, view = await ai_home(interaction)
        await safe_edit(interaction, embed=embed, view=view)

    # ------------------------------------------------------------------
    # Help-menu hook (the standard SuperBot pattern).
    # ------------------------------------------------------------------

    async def build_help_menu_view(
        self,
        interaction: discord.Interaction,
    ) -> tuple[discord.Embed, discord.ui.View]:
        """Direct-navigation hook used by ``help_cog.route``."""
        return await ai_home(interaction)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(AICog(bot))

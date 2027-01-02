"""Setup helpers and the join card.

``!setup`` / ``/setup`` live in :mod:`cogs.quicksetup_cog`.  This cog holds the
``/setup-*`` helper commands, posts the join card when the bot is added and
keeps saved setup messages usable after a restart.

Re-exports the launcher view and post helpers for callers that import them
from here.
"""

from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

# Imported for its registration side effect: section modules register into
# services.setup_sections.REGISTRY at import time. Without this the registry is
# empty at startup and the wizard renders "No setup sections available for this
# depth" until the hub (the only other importer) is opened.
import views.setup.sections  # noqa: F401
from cogs.setup._helpers import (
    build_status_embed as _build_status_embed,  # noqa: F401 — re-export
)
from cogs.setup._helpers import setup_status_reply as _setup_status_reply
from cogs.setup._helpers import toggle_delegate as _toggle_delegate
from core.runtime.permission_checks import admin_or_owner, app_admin_or_owner
from services import new_server_defaults, setup_access, setup_session
from views.setup import controls
from views.setup.launcher import (
    CARD_BUTTONS,
    SetupLauncherView,
    pick_launcher_channel,
    post_launcher,
)
from views.setup.launcher import _build_launcher_embed as _build_launcher_embed
from views.setup.resume import (
    LegacyResumeView,
    WizardResumeView,
    is_wizard_message,
    paused_embed,
    revive_quick_setup,
)

logger = logging.getLogger("bot.cogs.setup")


# ---------------------------------------------------------------------------
# Cog
# ---------------------------------------------------------------------------


class SetupCog(commands.Cog):
    """Setup-wizard launcher.

    Listens for ``on_guild_join`` and ``on_ready`` and keeps the
    launcher message in sync with the ``setup_session`` row.
    QuickSetupCog owns ``!setup`` and ``/setup``. This cog owns
    the persistent launcher and the advanced commands.

    The base ``SetupLauncherView`` is registered at ``cog_load`` so
    discord.py can dispatch interactions even before the resume
    sweep finishes (the rebound message has the same custom_ids).
    """

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def cog_load(self) -> None:
        self.bot.add_view(SetupLauncherView())
        self.bot.add_view(WizardResumeView())
        self.bot.add_view(LegacyResumeView())

    @commands.command(name="setupdescribe", aliases=["describesetup"])
    @commands.guild_only()
    @admin_or_owner()
    async def setup_describe_cmd(
        self,
        ctx: commands.Context,
        *,
        description: str = "",
    ) -> None:
        """Open the private setup suggestions command.

        Use /setup-describe without posting server details.
        """
        from cogs.setup._describe_entry import open_describe_from_prefix

        await open_describe_from_prefix(ctx, description)

    @app_commands.command(
        name="setup-describe",
        description="Review setup suggestions from channel names privately.",
    )
    @app_commands.describe(
        description="Legacy field. Ignored and never sent to AI.",
    )
    @app_commands.default_permissions(administrator=True)
    @app_admin_or_owner()
    @app_commands.guild_only()
    async def setup_describe_slash(
        self,
        interaction: discord.Interaction,
        description: str = "",
    ) -> None:
        """Ephemeral setup proposal (admin-gated)."""
        from cogs.setup._describe_entry import open_describe_from_slash

        await open_describe_from_slash(interaction, description)

    @app_commands.command(
        name="setup-depth",
        description="Pick the wizard depth (owner/delegated admin only).",
    )
    @app_commands.describe(depth="How long the setup is: quick, standard or advanced.")
    @app_commands.choices(
        depth=[
            app_commands.Choice(name="Quick", value="quick"),
            app_commands.Choice(name="Standard", value="standard"),
            app_commands.Choice(name="Advanced (all sections)", value="advanced"),
        ],
    )
    @app_commands.default_permissions(administrator=True)
    @app_admin_or_owner()
    @app_commands.guild_only()
    async def setup_depth_slash(
        self,
        interaction: discord.Interaction,
        depth: app_commands.Choice[str],
    ) -> None:
        """Set the persisted wizard depth without opening the hub.

        The hub's section list and the "Apply all recommended" button
        re-filter by the new depth on the next open. The skip set and
        any staged draft ops are preserved — only the depth pick is
        replaced.
        """
        guild = interaction.guild
        member = interaction.user
        if guild is None or not isinstance(member, discord.Member):
            await interaction.response.send_message(
                "Use `/setup-depth` from inside the server.",
                ephemeral=True,
            )
            return

        try:
            session = await setup_session.resume_session(guild.id)
        except Exception:
            logger.exception("setup_cog.setup_depth_slash: resume failed")
            session = None

        if not setup_access.can_apply_setup(member, session):
            await interaction.response.send_message(
                "Only the server owner or a delegated setup admin can "
                "change the wizard depth.",
                ephemeral=True,
            )
            return

        if session is None:
            # No session yet — create one so the depth choice persists.
            try:
                await setup_session.start_session(
                    guild_id=guild.id,
                    guild_name=guild.name,
                    owner_id=guild.owner_id or 0,
                )
            except Exception:
                logger.exception(
                    "setup_cog.setup_depth_slash: start_session failed",
                )
                await interaction.response.send_message(
                    "Could not initialise the setup session — see logs.",
                    ephemeral=True,
                )
                return

        try:
            await setup_session.set_depth(guild.id, depth.value)
        except Exception:
            logger.exception("setup_cog.setup_depth_slash: set_depth failed")
            await interaction.response.send_message(
                "Could not save the depth choice — see logs.",
                ephemeral=True,
            )
            return

        await interaction.response.send_message(
            f"✅ Depth set to **{depth.name}**. Run `!setup` / "
            f"`/setup` to see the filtered section list.",
            ephemeral=True,
        )

    @app_commands.command(
        name="setup-skip",
        description="Mark a setup section as skipped (owner/delegated admin only).",
    )
    @app_commands.describe(
        section="The part of the setup, like cleanup or channels.",
    )
    @app_commands.default_permissions(administrator=True)
    @app_admin_or_owner()
    @app_commands.guild_only()
    async def setup_skip_slash(
        self,
        interaction: discord.Interaction,
        section: str,
    ) -> None:
        """Add ``section`` to the session's skipped_sections set.

        The hub renders the section with a ⚠️ Skipped badge and the
        ``Apply all recommended`` button skips it. Use
        ``/setup-unskip`` to revert.
        """
        await self._toggle_skip(interaction, section, skipped=True)

    @app_commands.command(
        name="setup-unskip",
        description="Remove a section from the skipped set (owner/delegated admin only).",
    )
    @app_commands.describe(
        section="The part of the setup, like cleanup or channels.",
    )
    @app_commands.default_permissions(administrator=True)
    @app_admin_or_owner()
    @app_commands.guild_only()
    async def setup_unskip_slash(
        self,
        interaction: discord.Interaction,
        section: str,
    ) -> None:
        """Drop ``section`` from the session's skipped_sections set."""
        await self._toggle_skip(interaction, section, skipped=False)

    async def _toggle_skip(
        self,
        interaction: discord.Interaction,
        slug: str,
        *,
        skipped: bool,
    ) -> None:
        guild = interaction.guild
        member = interaction.user
        if guild is None or not isinstance(member, discord.Member):
            cmd = "skip" if skipped else "unskip"
            await interaction.response.send_message(
                f"Use `/setup-{cmd}` from inside the server.",
                ephemeral=True,
            )
            return

        try:
            session = await setup_session.resume_session(guild.id)
        except Exception:
            logger.exception("setup_cog._toggle_skip: resume failed")
            session = None

        if not setup_access.can_apply_setup(member, session):
            await interaction.response.send_message(
                "Only the server owner or a delegated setup admin can "
                "change a section's skipped state.",
                ephemeral=True,
            )
            return

        from services.setup_sections import REGISTRY

        if REGISTRY.get(slug) is None:
            available = ", ".join(f"`{s.slug}`" for s in REGISTRY.all())
            await interaction.response.send_message(
                f"Unknown section `{slug}`. Available: {available}",
                ephemeral=True,
            )
            return

        try:
            if skipped:
                await setup_session.mark_section_skipped(guild.id, slug)
            else:
                await setup_session.unmark_section_skipped(guild.id, slug)
        except Exception:
            verb = "mark" if skipped else "unmark"
            logger.exception("setup_cog._toggle_skip: %s failed", verb)
            await interaction.response.send_message(
                "Could not update the skip state — see logs.",
                ephemeral=True,
            )
            return

        verb = "skipped" if skipped else "un-skipped"
        await interaction.response.send_message(
            f"✅ Section `{slug}` {verb}.",
            ephemeral=True,
        )

    @app_commands.command(
        name="setup-reset",
        description="Clear all staged setup operations (owner/delegated admin only).",
    )
    @app_commands.default_permissions(administrator=True)
    @app_admin_or_owner()
    @app_commands.guild_only()
    async def setup_reset_slash(self, interaction: discord.Interaction) -> None:
        """Clear the per-guild setup draft without dismissing the session.

        Useful when the operator made mistakes while staging ops and
        wants a clean slate without flipping the session to
        ``dismissed`` (which would also clear the depth pick and
        skipped-section set).
        """
        guild = interaction.guild
        member = interaction.user
        if guild is None or not isinstance(member, discord.Member):
            await interaction.response.send_message(
                "Use `/setup-reset` from inside the server.",
                ephemeral=True,
            )
            return

        try:
            session = await setup_session.resume_session(guild.id)
        except Exception:
            logger.exception("setup_cog.setup_reset_slash: resume failed")
            session = None

        if not setup_access.can_apply_setup(member, session):
            await interaction.response.send_message(
                "Only the server owner or a delegated setup admin can "
                "clear the setup draft.",
                ephemeral=True,
            )
            return

        from services import setup_draft

        try:
            pending_before = await setup_draft.count(guild.id)
        except Exception:
            logger.exception("setup_cog.setup_reset_slash: count failed")
            await interaction.response.send_message(
                "I could not read the draft. Nothing was cleared. Try again.",
                ephemeral=True,
            )
            return

        if pending_before == 0:
            controls.retire(guild.id)
            await interaction.response.send_message(
                "The draft is already empty. Saved settings are unchanged. Run /setup to continue.",
                ephemeral=True,
            )
            return

        try:
            await setup_draft.clear(guild.id)
            controls.retire(guild.id)
        except Exception:
            logger.exception("setup_cog.setup_reset_slash: clear failed")
            await interaction.response.send_message(
                "I could not clear the draft. Please try again.",
                ephemeral=True,
            )
            return

        word = "choice" if pending_before == 1 else "choices"
        await interaction.response.send_message(
            f"✅ Cleared **{pending_before}** prepared {word}, including any that already matched. "
            "Saved settings are unchanged. Run /setup to continue.",
            ephemeral=True,
        )

    @app_commands.command(
        name="setup-delegate",
        description="Grant a member delegated setup-admin authority (owner only).",
    )
    @app_commands.describe(
        member="The member who may do the setup.",
    )
    @app_commands.default_permissions(administrator=True)
    @app_admin_or_owner()
    @app_commands.guild_only()
    async def setup_delegate_slash(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
    ) -> None:
        """Add ``member`` to the guild's ``delegated_admins`` set.

        Owner-only on purpose: delegation is a capability-significant
        change and must not be self-granted by other administrators.
        Idempotent — re-granting an existing delegate is a no-op at
        the DB layer.  After the grant succeeds the private setup
        channel's overwrites are recomputed so the new delegate gets
        explicit channel access.

        Body lives in :func:`cogs.setup._helpers.toggle_delegate` so
        the cog file stays under the S4.6 LOC ceiling.
        """
        await _toggle_delegate(interaction, member, grant=True)

    @app_commands.command(
        name="setup-undelegate",
        description="Revoke delegated setup-admin authority (owner only).",
    )
    @app_commands.describe(
        member="The member who may no longer do the setup.",
    )
    @app_commands.default_permissions(administrator=True)
    @app_admin_or_owner()
    @app_commands.guild_only()
    async def setup_undelegate_slash(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
    ) -> None:
        """Drop ``member`` from the guild's ``delegated_admins`` set.

        Owner-only.  Idempotent.  After the revoke succeeds the private
        setup channel's overwrites are recomputed so the revoked
        delegate loses explicit channel access (Discord administrator
        permissions may still let them view — see PRIVACY_NOTE on
        :mod:`services.setup_channel`).

        Body lives in :func:`cogs.setup._helpers.toggle_delegate`.
        """
        await _toggle_delegate(interaction, member, grant=False)

    @app_commands.command(
        name="setup-status",
        description="Quick at-a-glance setup state (read-only).",
    )
    @app_commands.default_permissions(administrator=True)
    @app_admin_or_owner()
    @app_commands.guild_only()
    async def setup_status_slash(self, interaction: discord.Interaction) -> None:
        """Ephemeral read-only status view.

        Surfaces the session lifecycle, depth choice, pending op
        count, and skipped section list without opening the
        interactive hub. Useful for "where am I?" peeks that don't
        want to enter the wizard.
        """
        guild = interaction.guild
        member = interaction.user
        if guild is None or not isinstance(member, discord.Member):
            await interaction.response.send_message(
                "Use `/setup-status` from inside the server.",
                ephemeral=True,
            )
            return

        text, embed = await _setup_status_reply(guild, member)
        if embed is not None:
            await interaction.response.send_message(embed=embed, ephemeral=True)
        else:
            await interaction.response.send_message(text, ephemeral=True)

    @commands.command(name="setupstatus", aliases=["setup-status", "setup_status"])
    @admin_or_owner()
    @commands.guild_only()
    async def setup_status_prefix(self, ctx: commands.Context) -> None:
        """Quick at-a-glance setup state — prefix twin of ``/setup-status``.

        The alias ``!setup-status`` directs you to /setup-status for private details.
        """
        if isinstance(ctx.author, discord.Member):
            await ctx.send("Use `/setup-status` for a private setup report.")

    @commands.Cog.listener()
    async def on_guild_join(self, guild: discord.Guild) -> None:
        await self._handle_join(guild)

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        await self._resume_launchers()

    async def _handle_join(self, guild: discord.Guild) -> None:
        """Internal entry point — split out for direct testing.

        A fresh install posts only a generic invitation. Creating a
        workspace requires an explicit choice after the private review.
        Keep existing anchors on rejoin, including inaccessible ones.
        """
        try:
            session = await setup_session.resume_session(guild.id)
            if session is None:
                await new_server_defaults.apply(guild)
            if session is not None and session.setup_channel_id is not None:
                channel_id = session.setup_channel_id
                message_id = session.setup_message_id
            else:
                channel, message = await post_launcher(guild)
                channel_id = channel.id if channel is not None else None
                message_id = message.id if message is not None else None
            await setup_session.start_session(
                guild_id=guild.id,
                guild_name=guild.name,
                owner_id=guild.owner_id or 0,
                setup_channel_id=channel_id,
                setup_message_id=message_id,
            )
        except Exception:
            logger.exception(
                "setup_cog.on_guild_join: handler failed for guild=%d",
                guild.id,
            )

    async def _resume_launchers(self) -> None:
        """Refresh every guild's launcher message in place; isolate failures."""
        for guild in list(self.bot.guilds):
            try:
                await revive_quick_setup(guild)
                await self._resume_one_launcher(guild)
            except Exception:
                logger.exception(
                    "setup_cog.on_ready: resume failed for guild=%d",
                    guild.id,
                )

    async def _resume_one_launcher(self, guild: discord.Guild) -> bool:
        """Refresh one guild's launcher message.

        Returns ``True`` when the message was edited, ``False`` when
        no row exists, the row has no channel/message ids, or the
        original message could not be fetched.
        """
        session = await setup_session.resume_session(guild.id)
        if session is None:
            return False
        if session.setup_channel_id is None or session.setup_message_id is None:
            return False

        channel = guild.get_channel(session.setup_channel_id)
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            logger.debug(
                "setup_cog.on_ready: channel %s not in guild %d cache.",
                session.setup_channel_id,
                guild.id,
            )
            return False

        try:
            message = await channel.fetch_message(session.setup_message_id)
        except discord.NotFound:
            logger.info(
                "setup_cog.on_ready: launcher message %s in guild %d is gone.",
                session.setup_message_id,
                guild.id,
            )
            return False
        except discord.Forbidden:
            logger.warning(
                "setup_cog.on_ready: cannot fetch launcher in #%s (guild=%d).",
                channel.name,
                guild.id,
            )
            return False
        except discord.HTTPException as exc:
            logger.warning(
                "setup_cog.on_ready: HTTP error fetching launcher in guild=%d: %s",
                guild.id,
                exc,
            )
            return False

        if is_wizard_message(message):
            if session.setup_status == "complete":
                return False
            try:
                await message.edit(
                    content=None, embed=paused_embed(), view=WizardResumeView()
                )
            except discord.HTTPException as exc:
                logger.warning(
                    "setup_cog.on_ready: wizard edit failed in guild=%d: %s",
                    guild.id,
                    exc,
                )
                return False
            return True

        view = SetupLauncherView(
            status=session.setup_status,
            shown=CARD_BUTTONS,
        )
        from services.setup_capabilities import Action, assess

        try:
            if assess(Action.EMBED, guild, channel=channel).available:
                await message.edit(
                    content=None, embed=_build_launcher_embed(session), view=view
                )
            else:
                await message.edit(
                    content="Press **Start Setup** to review access privately.",
                    embed=None,
                    view=view,
                )
        except discord.HTTPException as exc:
            logger.warning(
                "setup_cog.on_ready: edit_message failed for launcher in guild=%d: %s",
                guild.id,
                exc,
            )
            return False
        return True


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(SetupCog(bot))


__all__ = [
    "SetupCog",
    "SetupLauncherView",
    "pick_launcher_channel",
    "post_launcher",
    "setup",
]

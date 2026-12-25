"""Advanced setup. Only private replies include readiness or workspace links.

Owners and delegated admins may open a workspace. Ordinary administrators
can request a private read-only report. Neither a denied request nor an
unavailable session may create a workspace.
"""

from __future__ import annotations

import logging

import discord
from discord.ext import commands

from core.runtime.interaction_helpers import safe_defer, safe_followup
from services import setup_access, setup_session
from views.setup.wizard import jump_link, open_setup_workspace

logger = logging.getLogger("bot.cogs.setup.wizard_entry")


async def open_wizard_from_slash(interaction: discord.Interaction) -> None:
    """Slash-command entry point.  Ephemeral throughout."""
    guild = interaction.guild
    member = interaction.user
    if guild is None or not isinstance(member, discord.Member):
        await interaction.response.send_message(
            "Use `/setup` from inside the server.",
            ephemeral=True,
        )
        return

    if not await safe_defer(interaction, ephemeral=True, thinking=True):
        return
    session = await _resume_or_start(guild, member)
    if setup_access.can_apply_setup(member, session):
        if session is None:
            await safe_followup(
                interaction, "Setup is unavailable. Try again later.", ephemeral=True
            )
            return
        await _open_wizard_workspace_for_slash(interaction, guild, member, session)
        return

    if setup_access.is_setup_admin(member, session):
        from cogs.diagnostic._platform_embeds import build_setup_readiness_embed

        embed = await build_setup_readiness_embed(guild.id, guild=guild)
        if embed is None:
            await safe_followup(
                interaction,
                "Could not build the readiness scan.",
                ephemeral=True,
            )
            return
        await safe_followup(interaction, embed=embed, ephemeral=True)
        return

    await safe_followup(
        interaction,
        "Only the server owner, an administrator, or a delegated "
        "setup admin can open the setup wizard.",
        ephemeral=True,
    )


async def open_wizard_from_prefix(ctx: commands.Context) -> None:
    """Prefix-command entry point.  Posts a transient confirmation in the
    invoking channel (prefix replies can't be ephemeral; we keep the
    channel-side noise minimal).
    """
    guild = ctx.guild
    member = ctx.author
    if guild is None or not isinstance(member, discord.Member):
        await ctx.send("Run `!setup` from inside the server.")
        return

    session = await _resume_or_start(guild, member)
    if setup_access.can_apply_setup(member, session):
        if session is None:
            await ctx.send("Setup is unavailable. Try again later.")
            return
        await _open_wizard_workspace_for_prefix(ctx, guild, member, session)
        return

    if setup_access.is_setup_admin(member, session):
        await ctx.send("Use `/setup-advanced` for a private readiness report.")
        return

    await ctx.send(
        "Only the server owner, an administrator, or a delegated "
        "setup admin can open the setup wizard.",
    )


async def _resume_or_start(
    guild: discord.Guild,
    member: discord.Member,
) -> setup_session.SetupSession | None:
    """Only an authorized writer can initialize a missing session."""
    try:
        session = await setup_session.resume_session(guild.id)
    except Exception:
        logger.exception("_wizard_entry.resume failed")
        return None
    if session is None and setup_access.can_apply_setup(member, None):
        try:
            session = await setup_session.start_session(
                guild_id=guild.id,
                guild_name=guild.name,
                owner_id=guild.owner_id or member.id,
            )
        except Exception:
            logger.exception("_wizard_entry.start_session failed")
            session = None
    return session


async def _open_wizard_workspace_for_slash(
    interaction: discord.Interaction,
    guild: discord.Guild,
    member: discord.Member,
    session: setup_session.SetupSession | None,
) -> None:
    channel, message, reason = await open_setup_workspace(
        guild,
        member=member,
        session=session,
    )
    if reason == "no_channel" or channel is None:
        await safe_followup(
            interaction,
            "I couldn't verify a private workspace. Check the existing channel's "
            "privacy and my posting access. Creating one needs Manage Channels. "
            "Use `/setup` to continue privately without a channel.",
            ephemeral=True,
        )
        return
    if reason == "post_failed" or message is None:
        await safe_followup(
            interaction,
            f"The `#superbot-setup` channel exists ({channel.mention}) "
            "but I couldn't post the wizard there — check my permissions "
            "in that channel.",
            ephemeral=True,
        )
        return

    await safe_followup(
        interaction,
        f"Setup wizard is open in {channel.mention} — {jump_link(message)}.",
        ephemeral=True,
    )


async def _open_wizard_workspace_for_prefix(
    ctx: commands.Context,
    guild: discord.Guild,
    member: discord.Member,
    session: setup_session.SetupSession | None,
) -> None:
    channel, message, reason = await open_setup_workspace(
        guild,
        member=member,
        session=session,
    )
    if reason != "ok" or channel is None or message is None:
        await ctx.send(
            "The private wizard is unavailable. Use `/setup` for private alternatives."
        )
        return

    await ctx.send("The wizard is open in the private setup channel.")


__all__ = [
    "open_wizard_from_prefix",
    "open_wizard_from_slash",
]

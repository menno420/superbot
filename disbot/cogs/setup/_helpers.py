"""Setup cog helpers — module-level functions extracted from setup_cog.

The cog file holds the Discord-facing surface (commands + listeners);
these helpers handle the routine resolution + embed-building work
the commands compose. Extracting them keeps the cog under the S4.6
800-LOC ceiling and lets the helpers be unit-tested without a cog
fixture.

Exports:

* :func:`resolve_hub_entry` — gate-aware resolver that picks between
  the depth picker, the hub, the readiness embed, or denial based on
  the actor and the session state. Used by ``!setup`` and ``/setup``.
* :func:`build_status_embed` — read-only status snapshot for
  ``/setup-status``. Pure embed builder, no I/O.
"""

from __future__ import annotations

import logging

import discord

from services import setup_access, setup_channel, setup_session
from services.setup_session import SetupSession

logger = logging.getLogger("bot.cogs.setup.helpers")


async def resolve_hub_entry(
    member: discord.Member,
    guild: discord.Guild,
) -> (
    tuple[discord.Embed, discord.ui.View, str]
    | tuple[discord.Embed, None, str]
    | tuple[None, None, str]
):
    """Resolve the hub-entry response for ``member`` in ``guild``.

    Returns one of four shapes:

    * ``(depth_embed, depth_view, "depth_picker")`` — first-time entry
      for an apply-capable member with no depth chosen yet.
    * ``(hub_embed, hub_view, "hub")`` — member can apply setup and
      has a persisted depth; full hub renders, filtered by depth.
      Caller marks the session in progress.
    * ``(readiness_embed, None, "readiness")`` — member is a setup
      admin without apply authority; render the deterministic
      readiness embed instead.
    * ``(None, None, "denied")`` — member is not a setup admin.

    The helper performs no Discord send; the calling command decides
    whether to reply ephemerally (slash) or to ``ctx.send`` (prefix).
    """
    session = await setup_session.resume_session(guild.id)

    if setup_access.can_apply_setup(member, session):
        if session is None:
            try:
                session = await setup_session.start_session(
                    guild_id=guild.id,
                    guild_name=guild.name,
                    owner_id=guild.owner_id or 0,
                )
            except Exception:
                logger.exception(
                    "resolve_hub_entry: start_session failed",
                )
                session = None

        if session is not None and session.depth is None:
            from views.setup.depth_panel import (
                DepthPanelView,
                build_depth_embed,
            )

            view = DepthPanelView(member, session=session)
            return build_depth_embed(), view, "depth_picker"

        from services import setup_draft
        from views.setup.hub import SetupHubView, build_hub_embed

        # Prefer the typed row reader so the hub's progress badges
        # use ``section_slug`` provenance instead of the weaker
        # ``op_kinds`` heuristic (Phase 2 progress alignment).
        try:
            draft_rows = await setup_draft.list_rows(guild.id)
        except Exception:
            logger.exception(
                "resolve_hub_entry: setup_draft.list_rows failed",
            )
            draft_rows = []
        hub = SetupHubView(member, session=session)
        embed = build_hub_embed(
            session,
            pending_ops=len(draft_rows),
            draft_ops=draft_rows,
        )
        return embed, hub, "hub"

    if setup_access.is_setup_admin(member, session):
        from cogs.diagnostic._platform_embeds import build_setup_readiness_embed

        embed = await build_setup_readiness_embed(guild.id, guild=guild)
        return embed, None, "readiness"

    return None, None, "denied"


_STATUS_COLOR_BY_STATUS = {
    "pending": discord.Color.blurple(),
    "in_progress": discord.Color.gold(),
    "complete": discord.Color.green(),
    "dismissed": discord.Color.dark_grey(),
}


#: Owner words for the setup session state (re-test 2026-12-21: opening
#: Advanced alone printed ``in_progress`` / step ``depth``). The states are
#: shared by Essential Setup and the advanced editor, so they stay neutral;
#: only the ``depth`` step is the advanced editor's own.
_STATUS_WORDS = {
    "pending": "Not started",
    "in_progress": "Started, not finished",
    "complete": "Finished",
    "dismissed": "Dismissed",
}
_STEP_WORDS = {"depth": "advanced editor open — choosing how much to set up"}


def _step_words(step: str) -> str:
    return _STEP_WORDS.get(step, step.replace("_", " "))


def build_status_embed(
    session: SetupSession | None,
    *,
    pending_ops: int,
    essentials_line: str | None = None,
) -> discord.Embed:
    """Render a read-only status snapshot for ``/setup-status``.

    Pure helper — takes a resolved session + the pending-op count and
    returns the embed. No DB / Discord I/O. Mirrors the data points
    the hub embed surfaces (status, depth, current step, readiness
    score, pending ops, skipped sections) but with no buttons.
    """
    status = session.setup_status if session is not None else "no session"
    color = _STATUS_COLOR_BY_STATUS.get(status, discord.Color.blurple())
    embed = discord.Embed(
        title="🛰 Setup status",
        description=f"**Status:** {_STATUS_WORDS.get(status, status)}",
        color=color,
    )
    if essentials_line:
        # The shared checklist (services.setup_essentials) — the same count
        # Check my setup and Server Management show.
        embed.add_field(name="Essentials", value=essentials_line, inline=False)
    if session is None:
        embed.add_field(
            name="No session row",
            value=(
                "The bot has not recorded any setup session for this guild. "
                "Run `!setup` or `/setup` to start."
            ),
            inline=False,
        )
        return embed

    if session.depth:
        embed.add_field(name="Depth", value=session.depth.capitalize(), inline=True)
    if session.current_step:
        embed.add_field(
            name="Current step",
            value=_step_words(session.current_step),
            inline=True,
        )
    if session.last_readiness_score is not None:
        embed.add_field(
            name="Readiness",
            value=f"`{session.last_readiness_score}%`",
            inline=True,
        )
    embed.add_field(
        name="Pending operations",
        value=f"`{pending_ops}`",
        inline=True,
    )
    if session.skipped_sections:
        embed.add_field(
            name="Skipped sections",
            value=", ".join(f"`{s}`" for s in sorted(session.skipped_sections)),
            inline=False,
        )
    if session.delegated_admins:
        embed.add_field(
            name="Delegated admins",
            value=", ".join(f"<@{uid}>" for uid in session.delegated_admins),
            inline=False,
        )
    if session.setup_channel_id is not None:
        embed.add_field(
            name="Setup channel",
            value=f"<#{session.setup_channel_id}>",
            inline=True,
        )
    embed.set_footer(
        text=(
            "Status, depth, step and readiness describe the advanced setup "
            "editor (/setup-advanced). Read-only — run !setup to make changes."
        ),
    )
    return embed


async def toggle_delegate(
    interaction: discord.Interaction,
    member: discord.Member,
    *,
    grant: bool,
) -> None:
    """Owner-only grant or revoke of delegated setup-admin authority.

    Body of ``/setup-delegate`` and ``/setup-undelegate``.  Extracted
    out of :mod:`cogs.setup_cog` so the cog file stays under the
    S4.6 800-LOC ceiling enforced by
    ``tests/unit/invariants/test_cog_size.py``.

    Flow:

    1. Reject non-server-channel context, non-owner actors, bot
       targets, and the self-grant edge case (delegating the owner
       is a no-op).
    2. Resume the session row, starting one if necessary.
    3. Call :func:`services.setup_session.add_delegated_admin` or
       :func:`services.setup_session.remove_delegated_admin`; surface
       DB errors as ephemeral failure replies.
    4. Recompute setup-channel overwrites so the new delegate gains
       explicit channel access (or the revoked one loses it).  This
       step is best-effort — a failure does not roll back the
       delegation. Tell the owner if manual changes may be needed.
    5. Reply ephemerally with the privacy disclaimer.
    """
    guild = interaction.guild
    actor = interaction.user
    if guild is None or not isinstance(actor, discord.Member):
        cmd = "delegate" if grant else "undelegate"
        await interaction.response.send_message(
            f"Use `/setup-{cmd}` from inside the server.",
            ephemeral=True,
        )
        return

    if not setup_access.is_server_owner(actor):
        await interaction.response.send_message(
            "Only the server owner can grant or revoke delegated "
            "setup-admin authority.",
            ephemeral=True,
        )
        return

    if member.bot:
        await interaction.response.send_message(
            "Setup-admin delegation does not apply to bots.",
            ephemeral=True,
        )
        return

    if member.id == guild.owner_id:
        await interaction.response.send_message(
            "The server owner already has full setup authority — no delegation needed.",
            ephemeral=True,
        )
        return

    try:
        session = await setup_session.resume_session(guild.id)
    except Exception:
        logger.exception("toggle_delegate: resume failed")
        session = None

    if session is None:
        try:
            session = await setup_session.start_session(
                guild_id=guild.id,
                guild_name=guild.name,
                owner_id=guild.owner_id or 0,
            )
        except Exception:
            logger.exception("toggle_delegate: start_session failed")
            await interaction.response.send_message(
                "Could not initialise the setup session — see logs.",
                ephemeral=True,
            )
            return

    try:
        if grant:
            await setup_session.add_delegated_admin(
                guild.id,
                member.id,
                actor_id=actor.id,
            )
        else:
            await setup_session.remove_delegated_admin(
                guild.id,
                member.id,
                actor_id=actor.id,
            )
    except Exception:
        verb = "grant" if grant else "revoke"
        logger.exception("toggle_delegate: %s failed", verb)
        await interaction.response.send_message(
            "Could not update delegated-admin set — see logs.",
            ephemeral=True,
        )
        return

    updated = False
    try:
        refreshed = await setup_session.resume_session(guild.id)
        if refreshed is not None:
            updated = await setup_channel.recompute_setup_channel_overwrites(
                guild,
                refreshed,
            )
    except Exception:
        # Never reinstate a revoked grant from the pre-change session.
        logger.exception("toggle_delegate: could not refresh workspace access")

    verb = "delegated" if grant else "un-delegated"
    note = (
        ""
        if updated
        else (
            " If you have a setup channel, check that member’s View Channel access manually. "
            "I could not confirm the change there."
        )
    )
    await interaction.response.send_message(
        f"✅ {member.mention} {verb}.{note} {setup_channel.PRIVACY_NOTE}",
        ephemeral=True,
    )


__all__ = [
    "build_status_embed",
    "resolve_hub_entry",
    "toggle_delegate",
]


async def setup_status_reply(
    guild: discord.Guild,
    member: discord.Member,
) -> tuple[str, discord.Embed | None]:
    """The ``/setup-status`` · ``!setup-status`` answer for *member*.

    Returns ``(text, None)`` for a denial or for the "posted in the
    workspace" pointer, and ``("", embed)`` when the snapshot could not be
    posted to the setup workspace and must be shown to the caller directly.
    """
    try:
        session = await setup_session.resume_session(guild.id)
    except Exception:
        logger.exception("setup status: resume failed")
        session = None

    if not setup_access.is_setup_admin(member, session):
        return (
            "Only the server owner, an administrator, or a delegated "
            "setup admin can view setup status.",
            None,
        )

    from services import setup_draft

    try:
        pending_ops = await setup_draft.count(guild.id)
    except Exception:
        logger.exception("setup status: draft.count failed")
        pending_ops = 0

    essentials_line: str | None = None
    try:
        from services import setup_essentials

        status = await setup_essentials.collect(guild.id)
        essentials_line = (
            f"**{status.headline()}** — the same checklist as **Check my setup**."
        )
    except Exception:
        logger.exception("setup status: essentials read failed")
    embed = build_status_embed(
        session,
        pending_ops=pending_ops,
        essentials_line=essentials_line,
    )
    # Aggressive ephemeral policy: post the status snapshot to the
    # workspace as a durable notice (event log); the caller gets a short
    # pointer. The wizard anchor stays in place, so checking status
    # mid-wizard does not clobber state.
    from views.setup._anchor import push_setup_notice

    if await push_setup_notice(guild, embed=embed):
        channel_id = session.setup_channel_id if session is not None else None
        ref = f"<#{channel_id}>" if channel_id else "the setup workspace"
        return f"📋 Setup status posted in {ref}.", None
    # Workspace unreachable — show the snapshot to the caller instead.
    return "", embed

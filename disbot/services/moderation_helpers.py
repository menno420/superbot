"""Shared moderation helpers (S4.3 extraction; relocated to ``services/`` in A2).

These were top-level helpers in ``cogs/moderation_cog.py`` consumed by
the cog (panel embed + help-menu hook) and the 7 modals (interaction-
time permission check).  They now live in ``services/`` so both the cog
and ``views/moderation/*`` import them from the same allowed layer
(views may import services), clearing the tracked ``views → cogs``
layer-boundary debt without creating a circular import through
``cogs.moderation_cog``.

Names (kept identical to the pre-relocation layout so the diff stays
focused on relocation):

    _build_mod_panel_embed       — embed factory for the mod panel
    rank_refusal                 — hierarchy / owner check (commands + panel)
    _can_act_on_interaction      — the same check for a pressed button
    build_mod_logs_embed         — a member's moderation history
    _sweepable_channel           — narrow a surface's channel for the sweep
    render_warn_outcome_lines    — operator-facing warn reply line(s)
    render_cleanup_outcome_line  — operator-facing post-action sweep line
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Any

import discord
from discord import Member

from core.runtime import resources
from core.runtime.component_registry import stats_block
from utils.ui_constants import MOD_COLOR

if TYPE_CHECKING:
    from services import moderation_service
    from services.moderation_config import ModerationPolicy


def _warn_rule(policy: ModerationPolicy | None) -> str:
    """What this server's warnings lead to, for the panel."""
    if policy is None:
        return "Issue a warning"
    if policy.warn_escalation_action not in ("timeout", "kick", "ban"):
        return "Issue a warning (nothing automatic follows)"
    action = f"automatic {policy.warn_escalation_action}"
    return f"Issue a warning ({action} at {policy.warn_threshold})"


def _build_mod_panel_embed(
    guild: discord.Guild | None = None,
    policy: ModerationPolicy | None = None,
) -> discord.Embed:
    """Build the moderation panel embed.

    When *guild* is supplied (the live ``!modmenu`` / slash / help routes), a
    read-only **Bot readiness** field reports whether the bot actually holds
    Ban / Kick / Timeout and where its role sits in the hierarchy — so an
    operator can see *before* clicking why an action might fail (PR10).
    Restored persistent panels keep their original embed (no guild at restore
    time), so the field simply isn't shown there until the panel is reopened.
    *policy* supplies the server's own warning rule for the Warn line.
    """
    embed = stats_block(
        "🔨 Moderation Panel",
        [
            ("⚠️ Warn", _warn_rule(policy), True),
            ("⏳ Timeout", "Temporarily mute for N minutes", True),
            ("👢 Kick", "Remove from server", True),
            ("🚫 Ban", "Permanently ban", True),
            ("✅ Unban", "Lift a ban by user ID", True),
            ("📋 Mod Logs", "View moderation history", True),
            ("⬛ Clear Warnings", "Reset warning count", True),
        ],
        MOD_COLOR,
        description=(
            "Click a button to take a moderation action.\n"
            "You'll be prompted to enter the user and reason."
        ),
        footer="Any staff member with Moderate Members permission may use this panel.",
    )
    if guild is not None:
        from utils.moderation_feasibility import (
            evaluate_moderation_readiness,
            render_readiness_line,
        )

        readiness = evaluate_moderation_readiness(guild)
        embed.add_field(
            name="🤖 Bot readiness",
            value=render_readiness_line(readiness),
            inline=False,
        )
    return embed


def _sweepable_channel(
    channel: object,
) -> discord.TextChannel | discord.Thread | None:
    """Narrow a surface's channel to one the post-action sweep can scan.

    Only text channels and threads have meaningful message history to sweep;
    anything else (a category, a voice channel, ``None`` on a restored panel)
    yields ``None`` so ``moderation_service`` skips the optional cleanup.
    Keeping the check here means the cog and the panel modals narrow
    identically.
    """
    if isinstance(channel, (discord.TextChannel, discord.Thread)):
        return channel
    return None


def _can_act_on_interaction(
    interaction: discord.Interaction,
    member: Member,
) -> str | None:
    """:func:`rank_refusal` for whoever pressed the button."""
    actor = resources.resolve_member(interaction.guild, interaction.user.id)
    return rank_refusal(interaction.guild, actor, member)


def rank_refusal(
    guild: discord.Guild,
    actor: Member | None,
    member: Member,
) -> str | None:
    """Why *actor* may not moderate *member*, or ``None``.

    One rule for the commands and the panel. The server owner stands above every
    role, also without having one.
    """
    if member == guild.owner:
        return "❌ You cannot perform this action on the server owner."
    if actor and actor.id != guild.owner_id and member.top_role >= actor.top_role:
        return (
            "❌ You cannot perform this action on someone with an equal or higher role."
        )
    if member.top_role >= guild.me.top_role:
        return (
            "❌ I cannot perform this action — that member has a higher role than me."
        )
    return None


def render_timeout_line(member_mention: str, asked: int, applied: int) -> str:
    """What the timeout really became, for the command and the panel."""
    line = f"⏳ {member_mention} timed out for {applied} minute(s)."
    if applied < asked:
        line += " That is the longest this server allows."
    return line


def render_warn_outcome_lines(
    member_mention: str,
    reason: str,
    outcome: moderation_service.WarnOutcome,
) -> list[str]:
    """Render the operator-facing reply line(s) for a warn + any escalation.

    Shared by ``!warn`` and the panel's ``_WarnModal`` so both surfaces render
    one consistent message.  The escalation itself is **owned by**
    ``services.moderation_service.warn`` (PR10 third slice) — this only formats
    the :class:`~services.moderation_service.WarnOutcome` it returns.  The first
    line is always the warning confirmation; a second line reports the
    escalation (or the soft "I lack permission" notice when Discord refused it).
    """
    lines = [
        f"⚠️ {member_mention} warned ({outcome.count}/{outcome.threshold}). "
        f"Reason: {reason or 'No reason provided'}",
    ]
    action = outcome.escalation_action
    if outcome.escalation_blocked and action:
        lines.append(
            f"⚠️ Reached {outcome.threshold} warnings but I lack permission "
            f"to {action} this user.",
        )
    elif outcome.escalated and action == "timeout":
        lines.append(
            f"⏳ {member_mention} timed out for {outcome.timeout_minutes} "
            f"minutes ({outcome.threshold} warnings).",
        )
    elif outcome.escalated and action == "kick":
        lines.append(f"👢 {member_mention} kicked ({outcome.threshold} warnings).")
    elif outcome.escalated and action == "ban":
        lines.append(f"🚫 {member_mention} banned ({outcome.threshold} warnings).")
    return lines


def render_cleanup_outcome_line(
    member_mention: str,
    outcome: moderation_service.CleanupOutcome | None,
) -> str | None:
    """Render the post-action cleanup line for a kick/ban, or ``None`` to stay quiet.

    The sweep is **owned by** ``services.moderation_service`` (PR10 fourth slice)
    and only runs when the guild enables ``post_action_cleanup`` for the action;
    this just formats the returned
    :class:`~services.moderation_service.CleanupOutcome` so ``!kick`` / ``!ban``
    and the panel's kick/ban modals report it identically.  Returns ``None`` when
    no sweep was due or nothing was deleted (no line is shown).
    """
    if outcome is None or not outcome.requested:
        return None
    if outcome.blocked:
        return (
            f"🧽 Couldn't sweep {member_mention}'s recent messages here "
            "(I need Manage Messages + Read Message History)."
        )
    if outcome.deleted == 0:
        return None
    plural = "s" if outcome.deleted != 1 else ""
    suffix = f" ({outcome.failed} could not be removed)" if outcome.failed else ""
    return (
        f"🧽 Removed {outcome.deleted} recent message{plural} from "
        f"{member_mention} in this channel.{suffix}"
    )


# How a stored action reads in a member's history. ``auto_delete:<rule>`` rows are
# removals by the bot itself.
_ACTION_WORDS: dict[str, str] = {
    "warn": "⚠️ Warned",
    "timeout": "⏳ Timed out",
    "kick": "👢 Kicked",
    "ban": "🚫 Banned",
    "unban": "✅ Unbanned",
    "clearwarnings": "⬛ Warnings cleared",
    "post_action_cleanup": "🧽 Recent messages removed",
}
_RULE_WORDS: dict[str, str] = {
    "cleanup.prohibited_words": "banned word",
    "cleanup.command_access": "command not allowed there",
    "cleanup.command_policy": "command not allowed there",
    "automod.spam": "spam",
    "automod.cross_channel_spam": "spam in several channels",
    "automod.duplicate": "repeated message",
    "automod.invite_link": "invite link",
    "automod.caps": "too many capitals",
    "automod.mass_mentions": "too many mentions",
    "chain.violation": "broke the word chain rules",
    "counting.invalid": "wrong count",
}


def _action_words(action: str) -> str:
    root, _, rule = action.partition(":")
    if root == "auto_delete":
        return f"🗑️ Message removed ({_RULE_WORDS.get(rule, 'automatic rule')})"
    if root == "flag":
        return f"🚩 Reported to staff ({_RULE_WORDS.get(rule, 'automatic rule')})"
    return _ACTION_WORDS.get(root, root.replace("_", " ").capitalize())


def build_mod_logs_embed(
    member: Member, logs: Sequence[dict[str, Any]]
) -> discord.Embed:
    """A member's moderation history, for ``!modlogs`` and the panel alike."""
    embed = discord.Embed(
        title=f"📋 Mod Logs — {member.display_name}",
        color=MOD_COLOR,
    )
    if not logs:
        embed.description = "No moderation history found."
    for entry in logs:
        when = entry["timestamp"]
        stamp = (
            discord.utils.format_dt(when, "f")
            if isinstance(when, datetime)
            else str(when)
        )
        # 0 is how "nobody pressed a button" is stored.
        by = f"<@{entry['moderator_id']}>" if entry["moderator_id"] else "SuperBot"
        # Ten entries of at most 400 letters stay well under Discord's 6000.
        reason = str(entry["reason"] or "No reason provided")[:400]
        embed.add_field(
            name=_action_words(entry["action"]),
            value=f"{stamp} · by {by}\n{reason}",
            inline=False,
        )
    return embed

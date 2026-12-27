"""Support tickets — the read model + eligibility checks (read-only).

The query/decision half of the ``ticket`` subsystem.  Everything here is
side-effect-free: it reads :mod:`utils.db.tickets` (config, counts, blacklist)
and Discord state and returns typed values.  The audited *writes* live in
:mod:`services.ticket_mutation`.

Both the command surface (``cogs.ticket_cog``) and the AI action tool
(``services.ai_tools.open_support_ticket``) call :func:`check_open_eligibility`
before opening, so the per-user cap + blacklist + "is this guild even set up?"
rules have exactly one home.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import discord

from core.runtime import guild_resources
from services.setup_capabilities import Action, assess, private_channel
from services.setup_permission_guide import PERMISSIONS
from utils import db

logger = logging.getLogger("bot.services.ticket")

# Eligibility reason codes — stable strings so the AI tool / command surface
# can map them to copy without re-deriving the rule.
REASON_OK = "ok"
REASON_DISABLED = "disabled"  # subsystem off, or never configured
REASON_NOT_CONFIGURED = "not_configured"  # no staff role set yet
REASON_BLACKLISTED = "blacklisted"
REASON_LIMIT_REACHED = "limit_reached"

_DEFAULT_CATEGORY_NAME = "Tickets"


@dataclass(frozen=True)
class TicketConfig:
    """Typed view of a guild's ``ticket_config`` row."""

    guild_id: int
    enabled: bool
    staff_role_id: int | None
    category_id: int | None
    log_channel_id: int | None
    panel_channel_id: int | None
    panel_message_id: int | None
    max_open_per_user: int
    ping_staff_on_open: bool

    @property
    def category_name(self) -> str:
        """Name used to get-or-create the ticket category when no id is set."""
        return _DEFAULT_CATEGORY_NAME

    @property
    def is_set_up(self) -> bool:
        """True when the guild has done the minimum setup (a staff role)."""
        return self.enabled and self.staff_role_id not in (None, self.guild_id)


def ticket_staff_role(
    guild: discord.Guild,
    role_id: int | None,
) -> discord.Role | None:
    """Resolve the configured group, never the default role shared by all members."""
    if role_id is None or role_id == guild.id:
        return None
    role = guild_resources.resolve_role(guild, role_id=role_id)
    if role is None or role.id != role_id or role.guild.id != guild.id:
        return None
    return role


def transcript_destination(
    guild: discord.Guild,
    staff_role_id: int | None,
    channel_id: int | None,
) -> discord.TextChannel | None:
    """Recheck the bound audience and delivery permissions immediately before use."""
    role = ticket_staff_role(guild, staff_role_id)
    if role is None or channel_id is None:
        return None
    channel = guild.get_channel(channel_id)
    if (
        not isinstance(channel, discord.TextChannel)
        or channel.id != channel_id
        or not assess(
            Action.PRIVATE_LOG, guild, channel=channel, staff_roles=(role,)
        ).available
        or not assess(Action.FILE, guild, channel=channel).available
    ):
        return None
    return channel


def setup_issue(
    guild: discord.Guild,
    staff_role_id: int | None,
    log_channel_id: int | None,
) -> str | None:
    """Give every setup surface the same least-privilege alternatives."""
    if ticket_staff_role(guild, staff_role_id) is None:
        return "Choose an existing staff role for the people who answer tickets. The everyone role cannot be used."
    check = assess(Action.TICKET, guild)
    if not check.available:
        if not check.missing:
            return check.reason
        needs = ", ".join(PERMISSIONS[key].name for key in check.missing)
        return f"To create private ticket channels I need {needs}. You can skip tickets for now."
    if (
        log_channel_id is not None
        and transcript_destination(guild, staff_role_id, log_channel_id) is None
    ):
        return (
            "Choose a private staff channel or skip the transcript log. "
            "Deny View Channel to the everyone role, remove other non-staff access "
            "and allow SuperBot to view, post, embed links and attach files there."
        )
    return None


def private_ticket_ready(
    guild: discord.Guild,
    channel: discord.TextChannel,
    cfg: TicketConfig | None,
    opener_id: int,
) -> bool:
    """Require the intended audience before recording a ticket or posting its subject."""
    if cfg is None or not cfg.is_set_up or cfg.guild_id != guild.id:
        return False
    role = ticket_staff_role(guild, cfg.staff_role_id)
    return (
        role is not None
        and assess(Action.EMBED, guild, channel=channel).available
        and private_channel(guild, channel, (role,), allowed_members=(opener_id,))
        and channel.overwrites_for(role).view_channel is True
        and any(
            target.id == opener_id and overwrite.view_channel is True
            for target, overwrite in channel.overwrites.items()
        )
    )


@dataclass(frozen=True)
class OpenEligibility:
    """Whether a member may open a ticket right now, with a reason code."""

    allowed: bool
    reason: str
    open_count: int = 0
    max_open: int = 0

    @property
    def message(self) -> str:
        """A short human-facing explanation for the reason code."""
        if self.allowed:
            return "You can open a ticket."
        return {
            REASON_DISABLED: "The ticket system isn't enabled on this server.",
            REASON_NOT_CONFIGURED: (
                "The ticket system isn't set up yet — an admin needs to run "
                "`!ticketsetup` and choose a staff role first."
            ),
            REASON_BLACKLISTED: "You can't open tickets on this server.",
            REASON_LIMIT_REACHED: (
                "You already have an open ticket. Close it before opening another."
                if self.open_count == 1
                else f"You already have {self.open_count} open tickets. "
                "Close one before opening another."
            ),
        }.get(self.reason, "You can't open a ticket right now.")


def _to_config(row: dict[str, Any] | None) -> TicketConfig | None:
    if row is None:
        return None
    return TicketConfig(
        guild_id=int(row["guild_id"]),
        enabled=bool(row["enabled"]),
        staff_role_id=row["staff_role_id"],
        category_id=row["category_id"],
        log_channel_id=row["log_channel_id"],
        panel_channel_id=row["panel_channel_id"],
        panel_message_id=row["panel_message_id"],
        max_open_per_user=int(row["max_open_per_user"]),
        ping_staff_on_open=bool(row["ping_staff_on_open"]),
    )


async def get_config(guild_id: int) -> TicketConfig | None:
    """Return the guild's ticket config, or ``None`` if never configured."""
    return _to_config(await db.ticket_get_config(guild_id))


async def check_open_eligibility(guild_id: int, user_id: int) -> OpenEligibility:
    """Decide whether ``user_id`` may open a new ticket in ``guild_id``.

    The single source of truth for the open gate — enabled, configured, not
    blacklisted, and under the per-user open cap. Called by every open path.
    """
    cfg = await get_config(guild_id)
    if cfg is None or not cfg.enabled:
        return OpenEligibility(False, REASON_DISABLED)
    if not cfg.is_set_up:
        return OpenEligibility(False, REASON_NOT_CONFIGURED)
    if await db.ticket_is_blacklisted(guild_id, user_id):
        return OpenEligibility(False, REASON_BLACKLISTED)
    open_count = await db.ticket_count_open_for_user(guild_id, user_id)
    if open_count >= cfg.max_open_per_user:
        return OpenEligibility(
            False,
            REASON_LIMIT_REACHED,
            open_count=open_count,
            max_open=cfg.max_open_per_user,
        )
    return OpenEligibility(
        True,
        REASON_OK,
        open_count=open_count,
        max_open=cfg.max_open_per_user,
    )


async def list_user_open(guild_id: int, user_id: int) -> list[dict[str, Any]]:
    """A member's open tickets in the guild, newest first."""
    return await db.ticket_list_for_user(guild_id, user_id)


async def list_open(guild_id: int, *, limit: int = 25) -> list[dict[str, Any]]:
    """All open tickets in the guild, newest first (staff listing)."""
    return await db.ticket_list_open(guild_id, limit=limit)


async def get_ticket_for_channel(channel_id: int) -> dict[str, Any] | None:
    """The ticket bound to ``channel_id`` (for in-channel control buttons)."""
    return await db.ticket_get_by_channel(channel_id)


@dataclass(frozen=True)
class Transcript:
    """A rendered conversation. ``complete`` is False when reading it failed."""

    text: str
    complete: bool = True


async def build_transcript(channel: Any, *, max_messages: int = 5000) -> Transcript:
    """Render a plain-text transcript of a ticket channel, oldest first.

    Keeps the newest ``max_messages`` (the answer is usually at the end) and says
    so when older ones were left out. A header + one ``[time] author: content``
    line per message (attachments noted). Used on close to preserve the
    conversation for the log channel + the opener DM.
    """
    lines: list[str] = []
    complete = True
    try:
        async for msg in channel.history(limit=max_messages + 1, oldest_first=False):
            stamp = msg.created_at.strftime("%Y-%m-%d %H:%M")
            author = getattr(msg.author, "display_name", str(msg.author))
            # clean_content renders <@&id>/<@id>/<#id> as @Staff/@name/#chan —
            # the transcript is read outside Discord, where raw mentions are noise.
            clean = getattr(msg, "clean_content", None)
            content = (clean if isinstance(clean, str) else msg.content) or ""
            if msg.attachments:
                names = ", ".join(a.filename for a in msg.attachments)
                content = f"{content} [attachments: {names}]".strip()
            if not content and msg.embeds:
                content = "[embed]"
            lines.append(f"[{stamp}] {author}: {content}")
    except Exception:  # pragma: no cover — defensive; transcript is best-effort
        logger.exception(
            "ticket transcript: history read failed for channel %s",
            getattr(channel, "id", "?"),
        )
        if not lines:
            return Transcript(
                "Transcript unavailable (could not read channel history).",
                complete=False,
            )
        complete = False
    cut = len(lines) > max_messages
    lines = lines[:max_messages][::-1]
    header = f"Transcript — #{getattr(channel, 'name', 'ticket')} "
    header += f"({len(lines)} message(s))"
    if cut:
        header += (
            f"\nOnly the newest {max_messages} messages are here; "
            "older ones were left out."
        )
    if not complete:
        header += "\nThe older part of the conversation could not be read."
    return Transcript(
        header + "\n" + ("\n".join(lines) if lines else "(no messages)"),
        complete=complete,
    )

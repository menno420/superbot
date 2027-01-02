"""Support tickets — the audited write boundary.

Every state change for the ``ticket`` subsystem flows through here: opening a
ticket (which creates its private channel), claiming, closing (transcript +
DM + channel teardown), adding / removing participants, editing config, and the
blacklist.  Each write follows the platform mutation contract
(``docs/runtime_contracts.md`` §9):

* DB writes run inside one :func:`utils.db.transaction`;
* an audited :func:`services.audit_events.emit_audit_action` companion fires
  after commit;
* a catalogued EventBus signal (``ticket.opened`` / ``ticket.closed``) is
  emitted **after** commit, never inside the transaction.

Channel *creation* is delegated to
:class:`services.channel_lifecycle_service.ChannelLifecycleService` — the one
sanctioned manual channel creator (P0-4 / Q-0100).  Both the ticket and its transcript channel are
private at creation. Re-check the actual channel before use, even on an
otherwise successful lifecycle result.

A service must not import views, so this module never posts the welcome embed
or the Claim/Close control panel itself — it emits ``ticket.opened`` and
``cogs.ticket_cog`` renders the UI.  That keeps the command, panel-button, and
AI-natural-language open paths on one UI seam.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
import uuid
from dataclasses import dataclass
from typing import Any
from weakref import WeakValueDictionary

import discord

from core.events import bus
from core.runtime import guild_resources
from services import ticket_service
from services.audit_events import emit_audit_action
from services.channel_lifecycle_service import ChannelLifecycleService
from services.lifecycle import contracts as lc
from services.setup_capabilities import Action, assess
from utils import db
from utils.channel_privacy import staff_only_overwrites

logger = logging.getLogger("bot.services.ticket_mutation")

_SUBSYSTEM = "ticket"
_MAX_SUBJECT_LEN = 200
_CHANNEL_SLUG_RE = re.compile(r"[^a-z0-9]+")

# One opening at a time per (server, member): two quick presses would otherwise
# both pass the limit check. An entry disappears once nobody holds its lock.
_OPENING: WeakValueDictionary[tuple[int, int], asyncio.Lock] = WeakValueDictionary()


@dataclass(frozen=True)
class TicketOpenResult:
    """Outcome of an open attempt."""

    success: bool
    ticket_id: int = 0
    channel_id: int = 0
    message: str = ""
    reason: str = ""


@dataclass(frozen=True)
class TicketActionResult:
    """Outcome of a claim / close / add / remove / config write.

    ``channel_kept`` is set by a close that left the channel standing, so the
    closer must be told why.
    """

    success: bool
    message: str = ""
    channel_kept: bool = False


def _now() -> int:
    return int(time.time())


def _slug(name: str) -> str:
    """Discord-safe channel-name fragment from a display name."""
    slug = _CHANNEL_SLUG_RE.sub("-", name.lower()).strip("-")
    return slug[:24] or "user"


def _clean_subject(subject: str) -> str:
    subject = " ".join(subject.split()).strip()
    return subject[:_MAX_SUBJECT_LEN] if subject else "Support request"


# --------------------------------------------------------------------------- #
# Open
# --------------------------------------------------------------------------- #


async def open_ticket(
    guild: discord.Guild,
    opener: discord.Member,
    subject: str,
    *,
    source: str = "command",
    actor_type: str = "user",
) -> TicketOpenResult:
    """Open a ticket for ``opener``: create the private channel + the row.

    Re-checks eligibility (the per-user cap / blacklist / configured gate) so
    every caller — command, panel button, and the AI action tool — is bounded
    identically. On success, emits ``ticket.opened`` for ``cogs.ticket_cog`` to
    render the welcome + control panel.
    """
    lock = _OPENING.setdefault((guild.id, opener.id), asyncio.Lock())
    async with lock:
        return await _open_ticket(
            guild,
            opener,
            _clean_subject(subject),
            source=source,
            actor_type=actor_type,
        )


async def _open_ticket(
    guild: discord.Guild,
    opener: discord.Member,
    subject: str,
    *,
    source: str,
    actor_type: str,
) -> TicketOpenResult:
    """:func:`open_ticket` while this member's opening lock is held."""
    await release_vanished_tickets(guild, opener.id)
    eligibility = await ticket_service.check_open_eligibility(guild.id, opener.id)
    if not eligibility.allowed:
        return TicketOpenResult(
            False,
            message=eligibility.message,
            reason=eligibility.reason,
        )

    cfg = await ticket_service.get_config(guild.id)
    if cfg is None:  # pragma: no cover — eligibility already proved configured
        return TicketOpenResult(
            False,
            message="The ticket system isn't set up on this server.",
            reason=ticket_service.REASON_NOT_CONFIGURED,
        )

    staff = ticket_service.ticket_staff_role(guild, cfg.staff_role_id)
    if (
        cfg.guild_id != guild.id
        or not cfg.is_set_up
        or opener.guild.id != guild.id
        or staff is None
        or not assess(Action.TICKET, guild).available
    ):
        return TicketOpenResult(
            False,
            message="Private tickets are unavailable. Please ask staff to check ticket setup.",
            reason="privacy_failed",
        )

    # Deny public access in Discord's create request, even under a public category.
    # No later permission edit or temporary public channel is needed.
    channel_name = f"ticket-{_slug(opener.display_name)}"
    result = await ChannelLifecycleService().create_channels(
        guild,
        [channel_name],
        opener,
        category_id=cfg.category_id,
        category_name=cfg.category_name if cfg.category_id is None else None,
        kind="text",
        overwrites=_ticket_overwrites(guild, opener, staff),
        reason=f"Support ticket opened by {opener} ({source})",
        actor_type=actor_type,
    )
    if result.outcome != lc.SUCCESS or not result.applied:
        logger.warning(
            "ticket open: channel creation failed for guild=%s opener=%s: %s",
            guild.id,
            opener.id,
            result.first_error,
        )
        return TicketOpenResult(
            False,
            message=(
                "I couldn't create the ticket channel — I may be missing the "
                "**Manage Channels** permission."
            ),
            reason="channel_failed",
        )

    channel_id = result.applied[0].target_id
    channel: Any = guild.get_channel(channel_id)
    if channel is None:
        try:
            channel = await guild.fetch_channel(channel_id)
        except Exception:  # noqa: BLE001 — unresolvable → fail closed below
            logger.warning("ticket open: created channel %s not found", channel_id)

    private = (
        isinstance(channel, discord.TextChannel)
        and channel.id == channel_id
        and ticket_service.private_ticket_ready(guild, channel, cfg, opener.id)
    )
    if not private:
        logger.warning(
            "ticket open: could not make channel=%s private (guild=%s); removing it.",
            channel_id,
            guild.id,
        )
        if (
            isinstance(channel, discord.TextChannel)
            and channel.id == channel_id
            and channel.guild.id == guild.id
        ):
            try:
                await channel.delete(reason="Ticket could not be made private")
            except Exception:  # pragma: no cover — best-effort cleanup
                logger.exception("ticket open: non-private channel cleanup failed")
        return TicketOpenResult(
            False,
            message=(
                "I couldn't verify a private ticket channel. Please ask staff to check ticket setup."
            ),
            reason="privacy_failed",
        )

    # 3. Persist the ticket row.
    try:
        async with db.transaction() as conn:
            ticket_id = await db.ticket_create(
                guild.id,
                channel_id,
                opener.id,
                subject,
                source=source,
                created_at=_now(),
                conn=conn,
            )
    except Exception:
        logger.exception(
            "ticket open: row insert failed for guild=%s channel=%s; "
            "tearing the orphan channel down.",
            guild.id,
            channel_id,
        )
        if isinstance(channel, discord.TextChannel):
            try:
                await channel.delete(reason="Ticket row insert failed")
            except Exception:  # pragma: no cover — best-effort cleanup
                logger.exception("ticket open: orphan channel cleanup failed")
        return TicketOpenResult(
            False,
            message="Something went wrong saving the ticket. Please try again.",
            reason="db_failed",
        )

    # 4. Audit + advisory event (after commit).
    await _emit_audit(
        guild_id=guild.id,
        mutation_type="open",
        target=f"ticket:{ticket_id}",
        new_value=f"subject={subject!r} source={source}",
        actor_id=opener.id,
        actor_type=actor_type,
    )
    await _emit_bus(
        "ticket.opened",
        guild_id=guild.id,
        ticket_id=ticket_id,
        channel_id=channel_id,
        opener_id=opener.id,
        subject=subject,
        source=source,
    )

    mention = f"<#{channel_id}>"
    return TicketOpenResult(
        True,
        ticket_id=ticket_id,
        channel_id=channel_id,
        message=f"🎫 Opened your ticket: {mention}",
        reason=ticket_service.REASON_OK,
    )


def _ticket_overwrites(
    guild: discord.Guild,
    opener: discord.Member,
    staff: discord.Role,
) -> dict[Any, discord.PermissionOverwrite]:
    """Only participants may see and reply. No new moderation powers are needed."""
    overwrites = staff_only_overwrites(guild, [staff])
    for participant in (opener, staff):
        overwrites[participant] = discord.PermissionOverwrite(
            view_channel=True,
            send_messages=True,
            attach_files=True,
            embed_links=True,
            read_message_history=True,
        )
    return overwrites


# --------------------------------------------------------------------------- #
# Claim / close / participants
# --------------------------------------------------------------------------- #


async def claim_ticket(
    ticket: dict[str, Any],
    claimer: discord.Member,
) -> TicketActionResult:
    """Mark a ticket as claimed by ``claimer`` (staff)."""
    if ticket.get("status") != "open":
        return TicketActionResult(False, "This ticket is already closed.")
    if ticket.get("claimed_by"):
        who = f"<@{ticket['claimed_by']}>"
        if ticket["claimed_by"] == claimer.id:
            return TicketActionResult(False, "You've already claimed this ticket.")
        return TicketActionResult(False, f"Already claimed by {who}.")

    ticket_id = int(ticket["id"])
    async with db.transaction() as conn:
        claimed = await db.ticket_set_claim(ticket_id, claimer.id, conn=conn)
    if not claimed:
        return TicketActionResult(False, "Somebody else just took this ticket.")
    await _emit_audit(
        guild_id=int(ticket["guild_id"]),
        mutation_type="claim",
        target=f"ticket:{ticket_id}",
        new_value=f"claimed_by={claimer.id}",
        actor_id=claimer.id,
    )
    return TicketActionResult(True, f"✋ {claimer.mention} claimed this ticket.")


async def close_deleted_channel(guild: discord.Guild, channel_id: int) -> bool:
    """Close the ticket of a channel that no longer exists.

    A channel deleted by hand would otherwise leave its ticket open for good,
    and its opener at the open-ticket limit.
    """
    ticket = await db.ticket_get_by_channel(channel_id)
    if (
        ticket is None
        or ticket["status"] != "open"
        or int(ticket["guild_id"]) != guild.id
    ):
        return False
    ticket_id = int(ticket["id"])
    closer_id = guild.me.id
    reason = "channel deleted"
    async with db.transaction() as conn:
        closed = await db.ticket_close(
            ticket_id,
            closed_by=closer_id,
            close_reason=reason,
            closed_at=_now(),
            conn=conn,
        )
    if not closed:
        return False
    await _emit_audit(
        guild_id=guild.id,
        mutation_type="close",
        target=f"ticket:{ticket_id}",
        new_value=f"closed_by={closer_id} reason={reason!r}",
        actor_id=closer_id,
        actor_type="system",
    )
    await _emit_bus(
        "ticket.closed",
        guild_id=guild.id,
        ticket_id=ticket_id,
        channel_id=channel_id,
        opener_id=int(ticket["opener_id"]),
        closed_by=closer_id,
    )
    return True


async def release_vanished_tickets(guild: discord.Guild, user_id: int) -> None:
    """Close the member's tickets whose channel was deleted while we were away.

    Best effort, before the open-ticket limit is checked. Only Discord saying
    the channel is unknown counts; a missing cache entry or an outage does not.
    """
    try:
        for ticket in await db.ticket_list_for_user(guild.id, user_id):
            channel_id = int(ticket["channel_id"])
            if guild.get_channel(channel_id) is not None:
                continue
            try:
                await guild.fetch_channel(channel_id)
            except discord.NotFound:
                await close_deleted_channel(guild, channel_id)
            except discord.HTTPException:
                continue
    except Exception:  # noqa: BLE001 — opening is still checked against the rows
        logger.warning(
            "ticket: could not check for deleted channels in guild=%s",
            guild.id,
            exc_info=True,
        )


async def close_ticket(
    channel: discord.TextChannel,
    ticket: dict[str, Any],
    closer: discord.Member,
    *,
    reason: str | None = None,
    delete_after: bool = True,
) -> TicketActionResult:
    """Close a ticket: persist, post + DM a transcript, then tear the channel down.

    The database decides who closes: of two people closing at once, the second is
    told it is closed already. When the server keeps a transcript log and the
    conversation could not be saved anywhere, the channel stays.
    """
    if ticket.get("status") != "open":
        return TicketActionResult(False, "This ticket is already closed.")

    ticket_id = int(ticket["id"])
    guild = channel.guild
    cfg = await ticket_service.get_config(guild.id)

    transcript = await ticket_service.build_transcript(channel)

    async with db.transaction() as conn:
        closed = await db.ticket_close(
            ticket_id,
            closed_by=closer.id,
            close_reason=reason,
            closed_at=_now(),
            conn=conn,
        )
    if not closed:
        return TicketActionResult(False, "This ticket is already closed.")

    await _emit_audit(
        guild_id=guild.id,
        mutation_type="close",
        target=f"ticket:{ticket_id}",
        new_value=f"closed_by={closer.id} reason={reason!r}",
        actor_id=closer.id,
    )
    await _emit_bus(
        "ticket.closed",
        guild_id=guild.id,
        ticket_id=ticket_id,
        channel_id=channel.id,
        opener_id=int(ticket["opener_id"]),
        closed_by=closer.id,
    )

    keeps_log = cfg is not None and cfg.log_channel_id is not None
    if cfg is not None and keeps_log:
        # History and close notifications can outlive an admin's choice.
        # Never redirect an in-flight transcript to a newly selected audience.
        try:
            current = await ticket_service.get_config(guild.id)
        except Exception:
            logger.warning("ticket close: cannot verify transcript destination")
            current = None
        if (
            current is None
            or current.guild_id != guild.id
            or current.log_channel_id != cfg.log_channel_id
            or current.staff_role_id != cfg.staff_role_id
        ):
            cfg = None
    delivered = await _deliver_transcript(
        guild, cfg, ticket, transcript.text, closer, reason
    )
    if delete_after and keeps_log and not (delivered and transcript.complete):
        logger.warning(
            "ticket close: transcript not saved; channel %s kept", channel.id
        )
        return TicketActionResult(
            True,
            f"🔒 Ticket #{ticket_id} is closed, but I could not save the conversation, "
            "so this channel stays. Staff: check the transcript channel in "
            "`!ticketsetup`, and delete this channel yourself when it is no longer "
            "needed.",
            channel_kept=True,
        )

    if delete_after:
        try:
            await channel.delete(reason=f"Ticket #{ticket_id} closed by {closer}")
        except Exception:  # pragma: no cover — channel may already be gone
            logger.exception("ticket close: channel delete failed for %s", channel.id)

    return TicketActionResult(True, f"🔒 Ticket #{ticket_id} closed.")


async def _deliver_transcript(
    guild: discord.Guild,
    cfg: ticket_service.TicketConfig | None,
    ticket: dict[str, Any],
    transcript: str,
    closer: discord.Member,
    reason: str | None,
) -> bool:
    """Post the transcript to the log channel and DM the opener (best-effort).

    Returns whether at least one of the two arrived.
    """
    delivered = False
    ticket_id = int(ticket["id"])
    opener_id = int(ticket["opener_id"])
    subject = ticket.get("subject", "")

    def _file() -> discord.File:
        import io

        data = io.BytesIO(transcript.encode("utf-8"))
        return discord.File(data, filename=f"ticket-{ticket_id}-transcript.txt")

    embed = discord.Embed(
        title=f"🎫 Ticket #{ticket_id} closed",
        description=f"**Subject:** {subject}",
        color=discord.Color.dark_grey(),
    )
    embed.add_field(name="Opened by", value=f"<@{opener_id}>", inline=True)
    embed.add_field(name="Closed by", value=closer.mention, inline=True)
    if reason:
        embed.add_field(name="Reason", value=reason[:1024], inline=False)

    if cfg is not None and cfg.guild_id == guild.id and cfg.log_channel_id is not None:
        # A previous choice is not proof of today's audience. Never fall back to
        # another channel or clear the setting when access changes.
        log_channel = ticket_service.transcript_destination(
            guild,
            cfg.staff_role_id,
            cfg.log_channel_id,
        )
        if log_channel is None:
            logger.warning(
                "ticket close: transcript channel unavailable or not private"
            )
        else:
            try:
                await log_channel.send(embed=embed, file=_file())
                delivered = True
            except Exception:  # pragma: no cover — best-effort
                logger.exception("ticket close: log post failed")

    opener = guild_resources.resolve_member(guild, opener_id)
    if opener is not None:
        try:
            await opener.send(
                content=(
                    f"Your ticket **#{ticket_id}** in **{guild.name}** was closed. "
                    "A transcript is attached."
                ),
                file=_file(),
            )
            delivered = True
        except Exception:  # pragma: no cover — DMs may be closed
            logger.debug("ticket close: opener DM failed (DMs closed?)")
    return delivered


async def add_participant(
    channel: discord.TextChannel,
    member: discord.Member,
    actor: discord.Member,
) -> TicketActionResult:
    """Grant ``member`` access to a ticket channel."""
    if channel.permissions_for(member).view_channel:
        return TicketActionResult(
            True,
            f"{member.mention} can already see this ticket — nothing to change.",
        )
    try:
        await channel.set_permissions(
            member,
            view_channel=True,
            send_messages=True,
            read_message_history=True,
            reason=f"Added to ticket by {actor}",
        )
    except Exception:
        logger.exception("ticket add: set_permissions failed for %s", channel.id)
        return TicketActionResult(False, "I couldn't add that member.")
    ticket = await ticket_service.get_ticket_for_channel(channel.id)
    await _emit_audit(
        guild_id=channel.guild.id,
        mutation_type="add_participant",
        target=f"ticket:{ticket['id'] if ticket else 0}",
        new_value=f"added={member.id}",
        actor_id=actor.id,
    )
    return TicketActionResult(True, f"➕ Added {member.mention} to the ticket.")


async def remove_participant(
    channel: discord.TextChannel,
    member: discord.Member,
    actor: discord.Member,
) -> TicketActionResult:
    """Revoke ``member``'s access to a ticket channel."""
    ticket = await ticket_service.get_ticket_for_channel(channel.id)
    if ticket is not None and int(ticket.get("opener_id") or 0) == member.id:
        return TicketActionResult(
            False,
            "That's the person who opened this ticket — close the ticket instead.",
        )
    try:
        await channel.set_permissions(
            member,
            overwrite=None,
            reason=f"Removed from ticket by {actor}",
        )
    except Exception:
        logger.exception("ticket remove: set_permissions failed for %s", channel.id)
        return TicketActionResult(False, "I couldn't remove that member.")
    await _emit_audit(
        guild_id=channel.guild.id,
        mutation_type="remove_participant",
        target=f"ticket:{ticket['id'] if ticket else 0}",
        new_value=f"removed={member.id}",
        actor_id=actor.id,
    )
    return TicketActionResult(True, f"➖ Removed {member.mention} from the ticket.")


# --------------------------------------------------------------------------- #
# Config + blacklist
# --------------------------------------------------------------------------- #


_LOG_CHANNEL_NAME = "ticket-transcripts"


@dataclass
class TicketChannelResult:
    """Outcome of an auto-created ticket channel."""

    success: bool
    message: str = ""
    channel_id: int | None = None


async def create_log_channel(
    guild: discord.Guild,
    actor_id: int,
    *,
    staff_role_id: int | None,
    bind: bool = True,
) -> TicketChannelResult:
    """Auto-create a private ``#ticket-transcripts`` channel + set it as the log.

    Use the lifecycle seam with private overwrites from the start. Only bind
    a channel whose actual audience and permissions have been verified.
    """
    staff = ticket_service.ticket_staff_role(guild, staff_role_id)
    if staff is None:
        return TicketChannelResult(False, "Pick an existing staff role first.")
    if not assess(Action.CREATE_LOG, guild).available:
        return TicketChannelResult(
            False,
            "I can't create a private log. Pick an existing private staff channel or skip transcripts.",
        )
    result = await ChannelLifecycleService().create_channels(
        guild,
        [_LOG_CHANNEL_NAME],
        actor_id,
        kind="text",
        overwrites=staff_only_overwrites(guild, [staff]),
        reason="Ticket transcript log (auto-created via setup)",
    )
    if result.outcome != lc.SUCCESS or not result.applied:
        logger.warning(
            "ticket setup: log channel create failed for guild=%s: %s",
            guild.id,
            result.first_error,
        )
        return TicketChannelResult(
            False,
            "I couldn't create the log channel — I may be missing the "
            "**Manage Channels** permission.",
        )

    channel_id = result.applied[0].target_id
    channel = ticket_service.transcript_destination(guild, staff_role_id, channel_id)
    if channel is None:
        return TicketChannelResult(
            False,
            "I couldn't verify the new private log, so I didn't save it. "
            "Check channel access and pick a private staff channel.",
        )

    if bind:
        await update_config(guild.id, actor_id, log_channel_id=channel_id)
    return TicketChannelResult(
        True,
        f"✅ Created {channel.mention} for ticket transcripts.",
        channel_id=channel_id,
    )


async def update_config(
    guild_id: int,
    actor_id: int,
    **fields: Any,
) -> TicketActionResult:
    """Upsert ticket config (``staff_role_id`` / ``category_id`` / … ).

    A field left at ``None`` keeps its stored value; pass
    ``clear_log_channel=True`` to stop saving transcripts to a channel.
    """
    if fields.get("staff_role_id") == guild_id:
        return TicketActionResult(False, "Choose a specific staff role.")
    async with db.transaction() as conn:
        await db.ticket_upsert_config(
            guild_id,
            updated_at=_now(),
            conn=conn,
            **fields,
        )
    changed = dict(fields)
    if changed.pop("clear_log_channel", False):
        changed["log_channel_id"] = "none"
    await _emit_audit(
        guild_id=guild_id,
        mutation_type="config",
        target=f"guild:{guild_id}",
        new_value=", ".join(f"{k}={v}" for k, v in changed.items()) or "(no change)",
        actor_id=actor_id,
    )
    return TicketActionResult(True, "✅ Ticket settings updated.")


async def set_blacklist(
    guild_id: int,
    user_id: int,
    actor_id: int,
    *,
    blacklisted: bool,
    reason: str | None = None,
) -> TicketActionResult:
    """Add or remove a member from the ticket blacklist."""
    async with db.transaction() as conn:
        if blacklisted:
            await db.ticket_add_blacklist(
                guild_id,
                user_id,
                added_by=actor_id,
                reason=reason,
                added_at=_now(),
                conn=conn,
            )
        else:
            await db.ticket_remove_blacklist(guild_id, user_id, conn=conn)
    await _emit_audit(
        guild_id=guild_id,
        mutation_type="blacklist",
        target=f"user:{user_id}",
        new_value=f"blacklisted={blacklisted}",
        actor_id=actor_id,
    )
    verb = "added to" if blacklisted else "removed from"
    return TicketActionResult(True, f"<@{user_id}> {verb} the ticket blacklist.")


# --------------------------------------------------------------------------- #
# Audit / bus helpers
# --------------------------------------------------------------------------- #


async def _emit_audit(
    *,
    guild_id: int,
    mutation_type: str,
    target: str,
    new_value: str | None,
    actor_id: int | None,
    actor_type: str = "user",
) -> None:
    await emit_audit_action(
        mutation_id=str(uuid.uuid4()),
        subsystem=_SUBSYSTEM,
        mutation_type=mutation_type,
        target=target,
        scope="guild",
        guild_id=guild_id,
        prev_value=None,
        new_value=new_value,
        actor_id=actor_id,
        actor_type=actor_type,
        occurred_at=lc.now_utc(),
    )


async def _emit_bus(event: str, **payload: Any) -> None:
    try:
        await bus.emit(event, **payload)
    except Exception:  # pragma: no cover — publish-accepted; never raises up
        logger.exception("ticket: %s emission failed (DB state authoritative)", event)

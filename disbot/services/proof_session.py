"""Prize sessions on the proof channel — saving and restoring its permissions.

A prize session makes the proof channel visible to the winners only, by
replacing the channel's permission overwrites. This service owns the other
half: before the first grant it saves the exact permissions the channel had
(its overwrites, and whether it was synced to its category), and when the
session ends it puts exactly those back. The saved copy is persisted
(:mod:`utils.db.proof_channel_snapshots`), so it survives a restart.

Two rules keep a channel's real permissions from being lost:

* **No copy, no grant.** If the permissions can't be read or saved, nothing is
  changed (:class:`ProofSessionError`).
* **The copy outlives a failed restore.** It is deleted only after Discord
  accepted the restored permissions, so ending the session can be retried.

The cog (``cogs/proof_channel_cog.py``) runs the session itself: who gets
access, timers, audit and messages.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import discord

from core.runtime import resources
from utils.db import proof_channel_locks
from utils.db import proof_channel_snapshots as db

logger = logging.getLogger("bot.proof_session")

# What :func:`end` did (also the audit entry's new value).
RESTORED = "restored"
READ_ONLY = "read_only"

_ROLE = "role"
_MEMBER = "member"


class ProofSessionError(RuntimeError):
    """The session change was refused; the message is safe to show to staff."""


@dataclass(frozen=True)
class PermissionSnapshot:
    """The permissions a channel had before its prize session."""

    synced: bool
    category_id: int | None
    overwrites: tuple[dict[str, Any], ...]


def capture(channel: discord.TextChannel) -> PermissionSnapshot:
    """The channel's current permissions, as ids and permission bits."""
    saved = []
    for target, overwrite in channel.overwrites.items():
        allow, deny = overwrite.pair()
        # An uncached target comes back as a typed ``discord.Object``.
        is_role = isinstance(target, discord.Role) or (
            isinstance(target, discord.Object) and target.type is discord.Role
        )
        saved.append(
            {
                "id": target.id,
                "type": _ROLE if is_role else _MEMBER,
                "allow": allow.value,
                "deny": deny.value,
            },
        )
    return PermissionSnapshot(
        synced=bool(channel.permissions_synced),
        category_id=channel.category_id,
        overwrites=tuple(saved),
    )


def legacy_end_state(guild: discord.Guild) -> PermissionSnapshot:
    """The fixed read-only set older versions left behind.

    Only for a session that started before snapshots existed: what the channel
    looked like before it was never saved, so this is all there is to go back to.
    """
    view = discord.Permissions(view_channel=True).value
    saved = [
        {
            "id": guild.default_role.id,
            "type": _ROLE,
            "allow": view,
            "deny": discord.Permissions(send_messages=True).value,
        },
        {"id": guild.me.id, "type": _MEMBER, "allow": view, "deny": 0},
    ]
    return PermissionSnapshot(synced=False, category_id=None, overwrites=tuple(saved))


def looks_like_legacy_session(channel: discord.TextChannel) -> bool:
    """True when the overwrites are exactly what an older version's grant wrote.

    @everyone can't view, the bot can, and one or more members can view and
    send — nothing else. An untimed session from an older version left no row,
    so its shape is the only trace.
    """
    guild = channel.guild
    overwrites = dict(channel.overwrites)
    everyone = overwrites.pop(guild.default_role, None)
    me = overwrites.pop(guild.me, None)
    winner = discord.PermissionOverwrite(view_channel=True, send_messages=True)
    return (
        everyone == discord.PermissionOverwrite(view_channel=False)
        and me == discord.PermissionOverwrite(view_channel=True)
        and bool(overwrites)
        and all(
            not isinstance(target, discord.Role) and overwrite == winner
            for target, overwrite in overwrites.items()
        )
    )


def _unavailable(channel: discord.TextChannel, doing: str) -> ProofSessionError:
    """Log the current exception; return the error staff see for it."""
    logger.exception(
        "proof session: could not %s for guild=%s channel=%s",
        doing,
        channel.guild.id,
        channel.id,
    )
    return ProofSessionError(
        f"I couldn't {doing} for {channel.mention}, so I changed nothing. "
        "Please try again in a minute.",
    )


async def begin(channel: discord.TextChannel) -> bool:
    """Save the channel's permissions before a grant.

    Returns ``True`` when this call saved them, ``False`` when a session is
    already open: its copy is kept, because the channel now holds the
    winner-only set. Raises :class:`ProofSessionError` when the permissions
    can't be read or stored, or when an untimed session from an older version
    looks open: that winner's access must not be saved as the channel's own,
    and a private channel that merely looks the same must not be opened up.
    """
    guild = channel.guild
    try:
        if await db.get(guild.id, channel.id) is not None:
            return False
        if await proof_channel_locks.has_lock(guild.id, channel.id):
            # A timed session from an older version is still running; what is
            # there now is that winner's access, not the channel's own state.
            snapshot = legacy_end_state(guild)
        else:
            # Read from Discord, not the cache: right after a session ends the
            # cache can still hold that session's winner-only permissions.
            fresh = await _fetch(channel)
            if looks_like_legacy_session(fresh):
                raise ProofSessionError(
                    f"A prize session from before my last update looks open in "
                    f"{channel.mention}. End it with `-prize` first, then try "
                    "again. That leaves the channel read-only for everyone, "
                    "because its earlier permissions were never saved.",
                )
            snapshot = capture(fresh)
        return await db.insert_if_absent(
            guild_id=guild.id,
            channel_id=channel.id,
            synced=snapshot.synced,
            category_id=snapshot.category_id,
            overwrites=list(snapshot.overwrites),
        )
    except ProofSessionError:
        raise
    except Exception as exc:
        raise _unavailable(channel, "save the current permissions") from exc


async def _fetch(channel: discord.TextChannel) -> discord.TextChannel:
    """The channel as Discord has it now, not as the cache last saw it."""
    return await channel.guild.fetch_channel(channel.id)  # type: ignore[return-value]


async def end(channel: discord.TextChannel) -> str | None:
    """Put the channel's saved permissions back and forget them.

    Returns :data:`RESTORED`, :data:`READ_ONLY` (a session an older version
    started, which saved nothing) or ``None`` when no session was open and
    nothing was changed. Raises :class:`ProofSessionError` when the saved copy
    can't be read — "no session" and "can't tell" must not look the same — and
    ``discord.HTTPException`` when Discord refuses; the copy is kept then.
    """
    guild = channel.guild
    try:
        row = await db.get(guild.id, channel.id)
        # From Discord, not the cache: right after a session ended the cache can
        # still show its winner, which would read as an older version's session.
        legacy = row is None and (
            await proof_channel_locks.has_lock(guild.id, channel.id)
            or looks_like_legacy_session(await _fetch(channel))
        )
    except Exception as exc:
        raise _unavailable(channel, "read the saved permissions") from exc
    if row is not None:
        snapshot = PermissionSnapshot(
            synced=bool(row["synced"]),
            category_id=row["category_id"],
            overwrites=tuple(row["overwrites"]),
        )
    elif legacy:
        snapshot = legacy_end_state(guild)
    else:
        return None
    await _restore(channel, snapshot)
    await forget(guild.id, channel.id)
    return READ_ONLY if row is None else RESTORED


async def _restore(channel: discord.TextChannel, snapshot: PermissionSnapshot) -> None:
    """Put the saved permissions back exactly (raises ``discord.HTTPException``).

    A channel that was synced is synced again, so it also follows anything
    changed on its category in the meantime. If it was moved to another
    category since, its own saved overwrites are written instead.
    """
    guild = channel.guild
    category = guild.get_channel(snapshot.category_id) if snapshot.category_id else None
    if (
        snapshot.synced
        and category is not None
        and channel.category_id == snapshot.category_id
    ):
        await channel.edit(sync_permissions=True, reason="Prize session ended")
        return

    overwrites: dict[Any, discord.PermissionOverwrite] = {}
    uncached: list[Any] = []
    for saved in snapshot.overwrites:
        target: Any
        if saved["type"] == _ROLE:
            target = resources.resolve_role(guild, role_id=saved["id"])
            if target is None:
                continue  # the role was deleted during the session
        else:
            target = resources.resolve_member(guild, saved["id"])
            if target is None:
                target = discord.Object(id=saved["id"], type=discord.Member)
                uncached.append(target)
        overwrites[target] = discord.PermissionOverwrite.from_pair(
            discord.Permissions(saved["allow"]),
            discord.Permissions(saved["deny"]),
        )
    try:
        await channel.edit(overwrites=overwrites, reason="Prize session ended")
    except discord.HTTPException as exc:
        # Discord may refuse an overwrite for someone who has left. Don't let
        # one stale entry keep the winner's access open — but only drop people
        # Discord says are gone: not cached is not the same as left, and any
        # other failure is retried with everyone's permissions intact.
        if exc.status != 400:
            raise
        left = [target for target in uncached if await _has_left(guild, target.id)]
        if not left:
            raise
        for target in left:
            overwrites.pop(target, None)
        await channel.edit(overwrites=overwrites, reason="Prize session ended")


async def _has_left(guild: discord.Guild, member_id: int) -> bool:
    try:
        await guild.fetch_member(member_id)
    except discord.NotFound:
        return True
    return False


async def discard(guild_id: int, channel_id: int) -> None:
    """Drop the copy :func:`begin` just saved: Discord refused the grant."""
    try:
        await db.delete(guild_id, channel_id)
    except Exception:  # noqa: BLE001 — the kept copy is still the right one
        logger.exception(
            "proof session: could not drop an unused copy for guild=%s channel=%s",
            guild_id,
            channel_id,
        )


async def forget(guild_id: int, channel_id: int) -> None:
    """Drop all that is stored about a session (it ended, or the channel is gone)."""
    try:
        await db.delete_session(guild_id, channel_id)
    except Exception:  # noqa: BLE001 — the channel itself is already right
        logger.exception(
            "proof session: could not clear saved permissions for guild=%s channel=%s",
            guild_id,
            channel_id,
        )


async def open_elsewhere(channel: discord.TextChannel) -> list[int]:
    """The guild's *other* channels with an open session (the setting moved)."""
    try:
        open_ids = await db.channel_ids_for_guild(channel.guild.id)
    except Exception as exc:
        raise _unavailable(channel, "read the open prize sessions") from exc
    return [channel_id for channel_id in open_ids if channel_id != channel.id]


__all__ = [
    "READ_ONLY",
    "RESTORED",
    "PermissionSnapshot",
    "ProofSessionError",
    "begin",
    "capture",
    "discard",
    "end",
    "forget",
    "legacy_end_state",
    "looks_like_legacy_session",
    "open_elsewhere",
]

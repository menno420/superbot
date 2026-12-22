"""Uwulock service — the only path through which uwulocks are created or ended.

An uwulock makes the bot rewrite one member's messages in uwu style for a
while (the cog's message stage deletes each message and reposts the
rewrite through a webhook under the member's name). This service owns the
lock state and every write to ``uwulock_locks``:

1. Enforces the rules: the feature is enabled for the guild, the guild is
   under its lock limit, the duration is in range, and **a member can
   never remove their own lock** ("no escape").
2. Persists the deadline (:mod:`utils.db.uwulock`) so a restart neither
   frees the member early nor locks them forever — the cog's boot
   reconcile sweep reads :func:`load_all`.
3. Keeps an in-memory index of active locks so the per-message hot path
   (:func:`get_active`) costs no DB read for the vast majority of messages,
   which come from members who are not locked.
4. Audits every lock and unlock through
   :func:`services.audit_events.emit_audit_action` and emits the catalogued
   ``uwulock.locked`` / ``uwulock.unlocked`` events.

Discord checks that need objects (is the target a bot? does the actor hold
Manage Messages?) live in the cog; the data-level rules live here so they
hold for every caller.
"""

from __future__ import annotations

import asyncio
import logging
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from core.events import bus
from services.uwulock_config import (
    MAX_MINUTES,
    MIN_MINUTES,
    SUBSYSTEM,
    UwulockPolicy,
    is_enabled,
    load_policy,
)
from utils.db import uwulock as db
from utils.speech_styles import DEFAULT_STYLE, STYLE_KEYS, get_style

logger = logging.getLogger("bot.uwulock_service")

# Event names — also listed in core/events_catalogue.KNOWN_EVENTS.
EVT_UWULOCK_LOCKED = "uwulock.locked"
EVT_UWULOCK_UNLOCKED = "uwulock.unlocked"

# How many rewritten-message ids to remember so the message log can skip
# the deletes the relay itself made (see :func:`was_relayed`).
_RELAYED_MEMORY = 500

# The top line is stored for the recap only; cap what one row holds.
MAX_TOP_LINE_LEN = 300


class UwulockError(RuntimeError):
    """Base class for rejected uwulock requests (caller-facing, expected)."""


class UwulockDisabledError(UwulockError):
    """Uwulock is switched off for this guild."""


class UwulockLimitError(UwulockError):
    """The guild already has its maximum number of locked members."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        super().__init__(f"uwulock limit of {limit} reached")


class UwulockDurationError(UwulockError):
    """The requested duration is out of range."""


class UwulockStyleError(UwulockError):
    """The requested speech style does not exist."""


class SelfUnlockError(UwulockError):
    """A locked member tried to remove their own lock."""


@dataclass(frozen=True)
class UwuLock:
    """One active (or just-ended) uwulock."""

    guild_id: int
    user_id: int
    locked_by: int
    channel_id: int
    unlock_at: datetime
    locked_at: datetime
    message_count: int = 0
    top_line: str = ""
    top_score: int = 0
    style: str = DEFAULT_STYLE

    @property
    def is_server(self) -> bool:
        """True for a whole-server lock (stored under :data:`SERVER_USER_ID`)."""
        return self.user_id == SERVER_USER_ID

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> UwuLock:
        return cls(
            guild_id=int(row["guild_id"]),
            user_id=int(row["user_id"]),
            locked_by=int(row["locked_by"]),
            channel_id=int(row["channel_id"]),
            unlock_at=row["unlock_at"],
            locked_at=row["locked_at"],
            message_count=int(row.get("message_count") or 0),
            top_line=str(row.get("top_line") or ""),
            top_score=int(row.get("top_score") or 0),
            style=get_style(row.get("style")).key,
        )


# A whole-server lock is one ``uwulock_locks`` row stored under this user id
# (no Discord account has id 0), so it reuses the persisted deadline, the
# expiry timer, the boot sweep, the recap counters and guild teardown.
SERVER_USER_ID = 0

_active: dict[tuple[int, int], UwuLock] = {}
# Serialises lock admission per guild so two concurrent adds can't both pass
# the limit check while the first is still being written.
_guild_locks: dict[int, asyncio.Lock] = {}
_relayed: OrderedDict[int, None] = OrderedDict()


def _now() -> datetime:
    return datetime.now(tz=timezone.utc)


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------


def get_active(guild_id: int, user_id: int) -> UwuLock | None:
    """The member's active lock, from memory — the per-message hot path."""
    return _active.get((guild_id, user_id))


def active_for_guild(guild_id: int) -> list[UwuLock]:
    """Every active member lock in ``guild_id``, soonest-ending first.

    The whole-server lock is not a member lock: it is left out here (so it
    never counts toward ``max_locked``) and read with :func:`get_server_lock`.
    """
    locks = [
        lock
        for (gid, uid), lock in _active.items()
        if gid == guild_id and uid != SERVER_USER_ID
    ]
    return sorted(locks, key=lambda lock: lock.unlock_at)


def get_server_lock(guild_id: int) -> UwuLock | None:
    """The guild's whole-server lock, from memory — the per-message hot path."""
    return _active.get((guild_id, SERVER_USER_ID))


def locked_guilds() -> list[int]:
    """Every guild with an active lock, or with one being added right now."""
    adding = {guild_id for guild_id, lock in _guild_locks.items() if lock.locked()}
    return sorted(adding | {guild_id for guild_id, _ in _active})


async def load_all() -> list[UwuLock]:
    """Load every persisted lock into memory (the boot reconcile sweep)."""
    rows = await db.all_locks()
    locks = [UwuLock.from_row(row) for row in rows]
    for lock in locks:
        _active[(lock.guild_id, lock.user_id)] = lock
    return locks


# ---------------------------------------------------------------------------
# Writes
# ---------------------------------------------------------------------------


async def lock(
    guild_id: int,
    user_id: int,
    *,
    actor_id: int,
    channel_id: int,
    minutes: int | None = None,
    style: str | None = None,
    policy: UwulockPolicy | None = None,
) -> UwuLock:
    """Lock ``user_id`` for ``minutes`` in ``style`` (guild defaults when omitted).

    Re-locking an already locked member replaces the deadline and the style
    and keeps the running recap counters. Raises a :class:`UwulockError`
    subclass when a rule blocks the lock — nothing is written in that case.
    """
    if user_id == SERVER_USER_ID:
        raise UwulockError("use lock_server for a whole-server lock")
    return await _lock(
        guild_id,
        user_id,
        actor_id=actor_id,
        channel_id=channel_id,
        minutes=minutes,
        style=style,
        policy=policy,
    )


async def lock_server(
    guild_id: int,
    *,
    actor_id: int,
    channel_id: int,
    minutes: int | None = None,
    style: str | None = None,
    policy: UwulockPolicy | None = None,
) -> UwuLock:
    """Lock the whole server for ``minutes`` in ``style``.

    Every member's messages are rewritten except staff and bots (the stage
    decides who is exempt); a member's own lock wins over this one. It does
    not count toward ``max_locked``. Starting it again replaces the deadline
    and the style and keeps the recap counters. Same rule errors as
    :func:`lock`.
    """
    return await _lock(
        guild_id,
        SERVER_USER_ID,
        actor_id=actor_id,
        channel_id=channel_id,
        minutes=minutes,
        style=style,
        policy=policy,
    )


async def _lock(
    guild_id: int,
    user_id: int,
    *,
    actor_id: int,
    channel_id: int,
    minutes: int | None,
    style: str | None,
    policy: UwulockPolicy | None,
) -> UwuLock:
    server = user_id == SERVER_USER_ID
    async with _guild_locks.setdefault(guild_id, asyncio.Lock()):
        # Read inside the lock: a switch-off either sees this lock and ends it
        # (:func:`end_all_if_off` takes the same one) or is seen here.
        effective = policy if policy is not None else await load_policy(guild_id)
        if not effective.enabled:
            raise UwulockDisabledError("uwulock is disabled for this guild")
        duration = effective.default_minutes if minutes is None else minutes
        if not MIN_MINUTES <= duration <= MAX_MINUTES:
            raise UwulockDurationError(
                f"duration must be between {MIN_MINUTES} and {MAX_MINUTES} minutes",
            )
        chosen = (style or effective.default_style or DEFAULT_STYLE).strip().lower()
        if chosen not in STYLE_KEYS:
            raise UwulockStyleError(f"unknown style {chosen!r}")
        already = (guild_id, user_id) in _active
        if (
            not server
            and not already
            and len(active_for_guild(guild_id)) >= effective.max_locked
        ):
            raise UwulockLimitError(effective.max_locked)
        row = await db.upsert_lock(
            guild_id=guild_id,
            user_id=user_id,
            locked_by=actor_id,
            channel_id=channel_id,
            unlock_at=_now() + timedelta(minutes=duration),
            style=chosen,
        )
        if row is None:  # pragma: no cover — RETURNING always yields a row
            raise UwulockError("lock was not stored")
        record = UwuLock.from_row(row)
        _active[(guild_id, user_id)] = record
    await _audit(
        guild_id,
        user_id,
        mutation_type="uwulock.lock",
        new_value=f"{duration}m {chosen}",
        actor_id=actor_id,
        actor_type="admin",
    )
    await bus.emit(
        EVT_UWULOCK_LOCKED,
        guild_id=guild_id,
        user_id=user_id,
        actor_id=actor_id,
        minutes=duration,
        style=chosen,
        scope="server" if server else "member",
    )
    return record


async def unlock_server(
    guild_id: int,
    *,
    actor_id: int | None,
    reason: str,
) -> UwuLock | None:
    """End the whole-server lock; return the final record (for the recap).

    Returns ``None`` when the server was not locked.
    """
    return await unlock(guild_id, SERVER_USER_ID, actor_id=actor_id, reason=reason)


async def unlock(
    guild_id: int,
    user_id: int,
    *,
    actor_id: int | None,
    reason: str,
) -> UwuLock | None:
    """End ``user_id``'s lock; return the final record (for the recap).

    ``actor_id`` is ``None`` for the expiry timer. A member can never end
    their own lock (:class:`SelfUnlockError`). Returns ``None`` when the
    member was not locked.
    """
    if actor_id is not None and actor_id == user_id:
        raise SelfUnlockError("a member cannot remove their own uwulock")
    # Delete first: if the DB write fails the lock stays enforced (and the
    # caller sees the error) instead of silently ending in memory only.
    row = await db.delete_lock(guild_id, user_id)
    _active.pop((guild_id, user_id), None)
    if row is None:
        return None
    record = UwuLock.from_row(row)
    await _announce_unlock(record, actor_id=actor_id, reason=reason)
    return record


async def end_all_if_off(
    guild_id: int,
    *,
    on_ended: Callable[[list[UwuLock]], None],
) -> list[UwuLock]:
    """End every lock in the guild, members and server, if uwulock is off there.

    Returns the final records (for the recaps). The switch is read, and the
    locks deleted, under the lock that admission takes: an ``add`` running at
    the same moment is ended here or refused there, and a lock added after
    uwulock is back on is never touched. ``on_ended`` runs before the next
    ``add`` can start, so the caller's clean-up can't hit a newer lock.
    """
    async with _guild_locks.setdefault(guild_id, asyncio.Lock()):
        if await is_enabled(guild_id):
            return []
        records = [UwuLock.from_row(row) for row in await db.delete_all(guild_id)]
        for key in [key for key in _active if key[0] == guild_id]:
            _active.pop(key, None)
        on_ended(records)
    for record in records:
        await _announce_unlock(record, actor_id=None, reason="switched_off")
    return records


async def _announce_unlock(
    record: UwuLock,
    *,
    actor_id: int | None,
    reason: str,
) -> None:
    await _audit(
        record.guild_id,
        record.user_id,
        mutation_type="uwulock.unlock",
        new_value=reason,
        actor_id=actor_id,
        actor_type="admin" if actor_id is not None else "system",
    )
    await bus.emit(
        EVT_UWULOCK_UNLOCKED,
        guild_id=record.guild_id,
        user_id=record.user_id,
        actor_id=actor_id,
        reason=reason,
        message_count=record.message_count,
        scope="server" if record.is_server else "member",
    )


async def record_relay(
    guild_id: int,
    user_id: int,
    *,
    message_id: int,
    channel_id: int,
    line: str,
    score: int,
) -> None:
    """Count one rewritten message toward the lock's recap.

    Only a message written in the lock's own channel can become the recap's
    quoted "most unhinged line" — the recap is posted in that channel, so a
    line from anywhere else (a private channel) must never be quoted there.
    Messages elsewhere still count.

    Also remembers ``message_id`` (the deleted original) so the message log
    does not report the relay's own delete as a deletion.
    """
    mark_relayed(message_id)
    current = _active.get((guild_id, user_id))
    if current is None:
        return
    if channel_id != current.channel_id:
        line, score = "", 0
    line = line[:MAX_TOP_LINE_LEN]
    better = score > current.top_score
    _active[(guild_id, user_id)] = replace(
        current,
        message_count=current.message_count + 1,
        top_line=line if better else current.top_line,
        top_score=score if better else current.top_score,
    )
    try:
        await db.record_message(guild_id, user_id, line=line, score=score)
    except Exception:  # noqa: BLE001 — the recap counter is best-effort
        logger.exception(
            "uwulock: failed to record message for guild=%s user=%s",
            guild_id,
            user_id,
        )


def mark_relayed(message_id: int) -> None:
    """Remember a message the relay deleted (bounded memory)."""
    _relayed[message_id] = None
    while len(_relayed) > _RELAYED_MEMORY:
        _relayed.popitem(last=False)


def forget_relayed(message_id: int) -> None:
    """The relay did not delete this message after all."""
    _relayed.pop(message_id, None)


def was_relayed(message_id: int) -> bool:
    """True when the uwulock relay itself deleted ``message_id``."""
    return message_id in _relayed


def forget_guild(guild_id: int) -> None:
    """Drop a departed guild's locks from memory (the DB rows go in teardown)."""
    for key in [key for key in _active if key[0] == guild_id]:
        _active.pop(key, None)
    _guild_locks.pop(guild_id, None)


def _reset_for_tests() -> None:
    _active.clear()
    _relayed.clear()
    _guild_locks.clear()


async def _audit(
    guild_id: int,
    user_id: int,
    *,
    mutation_type: str,
    new_value: str | None,
    actor_id: int | None,
    actor_type: str,
) -> None:
    from services.audit_events import emit_audit_action

    try:
        await emit_audit_action(
            mutation_id=str(uuid4()),
            subsystem=SUBSYSTEM,
            mutation_type=mutation_type,
            target=(
                f"guild:{guild_id}"
                if user_id == SERVER_USER_ID
                else f"member:{user_id}"
            ),
            scope="guild",
            guild_id=guild_id,
            prev_value=None,
            new_value=new_value,
            actor_id=actor_id,
            actor_type=actor_type,
            occurred_at=_now(),
        )
    except Exception:  # noqa: BLE001 — audit is best-effort; the row is authoritative
        logger.exception("uwulock: audit emit failed for %s", mutation_type)


__all__ = [
    "EVT_UWULOCK_LOCKED",
    "EVT_UWULOCK_UNLOCKED",
    "MAX_TOP_LINE_LEN",
    "SERVER_USER_ID",
    "SelfUnlockError",
    "UwuLock",
    "UwulockDisabledError",
    "UwulockDurationError",
    "UwulockError",
    "UwulockLimitError",
    "UwulockStyleError",
    "active_for_guild",
    "forget_guild",
    "get_active",
    "get_server_lock",
    "load_all",
    "lock",
    "lock_server",
    "mark_relayed",
    "record_relay",
    "unlock",
    "unlock_server",
    "was_relayed",
]

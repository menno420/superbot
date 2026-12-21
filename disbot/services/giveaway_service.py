"""Giveaways — the write boundary for ``giveaways`` / ``giveaway_entries``.

A giveaway is a staff-posted message with an Enter button. This service owns
its rows: :func:`create` (validated, capped per guild), :func:`enter` /
:func:`leave`, :func:`finish` (running → ended / cancelled, exactly once),
and :func:`draw`, the random pick, kept pure so it is testable without
Discord. Starting, ending, cancelling and rerolling are audited through
:func:`services.audit_events.emit_audit_action`; entries are not (one row per
click would drown the audit log).

Discord work — posting the message, announcing winners, granting the proof
channel — stays in ``cogs/proof_channel_cog.py``.
"""

from __future__ import annotations

import logging
import secrets
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from services.giveaway_config import (
    MAX_DURATION_SECONDS,
    MAX_PRIZE_LEN,
    MAX_RUNNING_PER_GUILD,
    MAX_WINNERS,
    MIN_DURATION_SECONDS,
    MIN_WINNERS,
    SUBSYSTEM,
)
from utils.db import giveaways as db

logger = logging.getLogger("bot.services.giveaway")

STATUS_RUNNING = "running"
STATUS_ENDED = "ended"
STATUS_CANCELLED = "cancelled"


class GiveawayError(ValueError):
    """A giveaway request that cannot be carried out; the message is user-facing."""


@dataclass(frozen=True)
class Giveaway:
    """One giveaway row."""

    id: int
    guild_id: int
    channel_id: int
    message_id: int | None
    host_id: int
    prize: str
    winners_count: int
    required_role_id: int | None
    ends_at: datetime
    status: str
    winner_ids: tuple[int, ...]

    @property
    def running(self) -> bool:
        return self.status == STATUS_RUNNING

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> Giveaway:
        return cls(
            id=int(row["id"]),
            guild_id=int(row["guild_id"]),
            channel_id=int(row["channel_id"]),
            message_id=int(row["message_id"]) if row.get("message_id") else None,
            host_id=int(row["host_id"]),
            prize=str(row["prize"]),
            winners_count=int(row["winners_count"]),
            required_role_id=(
                int(row["required_role_id"]) if row.get("required_role_id") else None
            ),
            ends_at=row["ends_at"],
            status=str(row["status"]),
            winner_ids=tuple(int(w) for w in (row.get("winner_ids") or ())),
        )


def validate_request(prize: str, winners: int, duration_seconds: int) -> str:
    """Check a start request; return the cleaned prize text or raise."""
    cleaned = " ".join(prize.split())
    if not cleaned:
        raise GiveawayError("Say what the prize is.")
    if len(cleaned) > MAX_PRIZE_LEN:
        raise GiveawayError(f"The prize can be at most {MAX_PRIZE_LEN} characters.")
    if not MIN_WINNERS <= winners <= MAX_WINNERS:
        raise GiveawayError(
            f"Winners must be between {MIN_WINNERS} and {MAX_WINNERS}.",
        )
    if not MIN_DURATION_SECONDS <= duration_seconds <= MAX_DURATION_SECONDS:
        raise GiveawayError(
            "A giveaway runs for at least 1 minute and at most 30 days."
        )
    return cleaned


async def create(
    *,
    guild_id: int,
    channel_id: int,
    host_id: int,
    prize: str,
    winners: int,
    duration_seconds: int,
    required_role_id: int | None = None,
) -> Giveaway:
    """Create a running giveaway (the caller posts its message next)."""
    cleaned = validate_request(prize, winners, duration_seconds)
    running = await db.running_for_guild(guild_id)
    if len(running) >= MAX_RUNNING_PER_GUILD:
        raise GiveawayError(
            f"This server already has {MAX_RUNNING_PER_GUILD} giveaways running.",
        )
    row = await db.create(
        guild_id=guild_id,
        channel_id=channel_id,
        host_id=host_id,
        prize=cleaned,
        winners_count=winners,
        required_role_id=required_role_id,
        ends_at=datetime.now(tz=timezone.utc) + timedelta(seconds=duration_seconds),
    )
    giveaway = Giveaway.from_row(row)
    await _audit(giveaway, "giveaway.start", new_value=cleaned, actor_id=host_id)
    return giveaway


async def attach_message(giveaway_id: int, message_id: int) -> None:
    """Record the posted message, so the Enter button can find the giveaway."""
    await db.set_message(giveaway_id, message_id)


async def discard(giveaway_id: int) -> None:
    """Drop a giveaway whose message could not be posted."""
    await db.delete_unposted(giveaway_id)


async def get(giveaway_id: int) -> Giveaway | None:
    row = await db.get(giveaway_id)
    return Giveaway.from_row(row) if row else None


async def get_by_message(message_id: int) -> Giveaway | None:
    row = await db.get_by_message(message_id)
    return Giveaway.from_row(row) if row else None


async def running_for_guild(guild_id: int) -> list[Giveaway]:
    return [Giveaway.from_row(r) for r in await db.running_for_guild(guild_id)]


async def all_running() -> list[Giveaway]:
    return [Giveaway.from_row(r) for r in await db.all_running()]


ENTERED = "entered"
ALREADY_ENTERED = "already"
CLOSED = "closed"


async def enter(giveaway: Giveaway, user_id: int) -> str:
    """Enter ``user_id``: :data:`ENTERED`, :data:`ALREADY_ENTERED`, or
    :data:`CLOSED` (ended, cancelled, or past its end time — checked in the
    same statement as the insert, so it cannot race the draw).
    """
    is_open, inserted = await db.add_entry(giveaway.id, user_id)
    if not is_open:
        return CLOSED
    return ENTERED if inserted else ALREADY_ENTERED


async def leave(giveaway: Giveaway, user_id: int) -> bool:
    """Withdraw ``user_id``'s entry; ``False`` when they had none."""
    return await db.remove_entry(giveaway.id, user_id)


async def entry_count(giveaway_id: int) -> int:
    return await db.entry_count(giveaway_id)


async def entry_ids(giveaway_id: int) -> list[int]:
    return await db.entry_ids(giveaway_id)


def draw(
    entrants: Iterable[int],
    count: int,
    *,
    exclude: Iterable[int] = (),
    eligible: Callable[[int], bool] = lambda _uid: True,
    rng: Any = None,
) -> list[int]:
    """Pick up to ``count`` distinct winners at random.

    ``exclude`` (members already drawn) and anyone ``eligible`` rejects (left
    the server, lost the required role) are never picked. Fewer eligible
    entrants than ``count`` means everyone eligible wins.
    """
    skip = set(exclude)
    pool = [uid for uid in dict.fromkeys(entrants) if uid not in skip and eligible(uid)]
    if count <= 0 or not pool:
        return []
    picker = rng if rng is not None else secrets.SystemRandom()
    return list(picker.sample(pool, min(count, len(pool))))


async def finish(
    giveaway_id: int,
    *,
    cancelled: bool = False,
    actor_id: int | None,
) -> Giveaway | None:
    """End (or cancel) a running giveaway, exactly once.

    Returns the giveaway as it now is, or ``None`` when it was not running —
    the end timer and a staff command can race, and only one of them wins.
    """
    status = STATUS_CANCELLED if cancelled else STATUS_ENDED
    row = await db.finish(giveaway_id, status)
    if row is None:
        return None
    giveaway = Giveaway.from_row(row)
    await _audit(
        giveaway,
        "giveaway.cancel" if cancelled else "giveaway.end",
        new_value=status,
        actor_id=actor_id,
    )
    return giveaway


async def end_and_draw(
    giveaway_id: int,
    *,
    eligible: Callable[[int], bool],
    actor_id: int | None,
) -> tuple[Giveaway, list[int], int] | None:
    """End a running giveaway and draw its winners in **one** transaction.

    Returns ``(giveaway, winner_ids, entrant_count)``, or ``None`` when it was
    not running (the end timer and a staff end race; only one draws). Ending
    and storing the winners commit together, so a crash or a failed write can
    never leave a giveaway ended with no draw: it stays running and the timer
    (or the boot sweep) tries again.
    """
    from utils.db import transaction

    async with transaction() as conn:
        row = await db.finish(giveaway_id, STATUS_ENDED, conn=conn)
        if row is None:
            return None
        giveaway = Giveaway.from_row(row)
        entrants = await db.entry_ids(giveaway_id, conn=conn)
        winner_ids = draw(entrants, giveaway.winners_count, eligible=eligible)
        if winner_ids:
            await db.add_winners(giveaway_id, winner_ids, conn=conn)
    giveaway = replace(giveaway, winner_ids=tuple(winner_ids))
    await _audit(giveaway, "giveaway.end", new_value=STATUS_ENDED, actor_id=actor_id)
    return giveaway, winner_ids, len(entrants)


async def record_winners(
    giveaway: Giveaway,
    winner_ids: list[int],
    *,
    actor_id: int | None,
    reroll: bool = False,
) -> None:
    """Store drawn winners (a reroll adds to them, so nobody is drawn twice)."""
    if not winner_ids:
        return
    await db.add_winners(giveaway.id, winner_ids)
    if reroll:
        await _audit(
            giveaway,
            "giveaway.reroll",
            new_value=",".join(str(w) for w in winner_ids),
            actor_id=actor_id,
        )


async def _audit(
    giveaway: Giveaway,
    mutation_type: str,
    *,
    new_value: str | None,
    actor_id: int | None,
) -> None:
    from services.audit_events import emit_audit_action

    try:
        await emit_audit_action(
            mutation_id=str(uuid4()),
            subsystem=SUBSYSTEM,
            mutation_type=mutation_type,
            target=f"giveaway:{giveaway.id}",
            scope="guild",
            guild_id=giveaway.guild_id,
            prev_value=None,
            new_value=new_value,
            actor_id=actor_id,
            actor_type="user" if actor_id is not None else "system",
            occurred_at=datetime.now(tz=timezone.utc),
        )
    except Exception:  # noqa: BLE001 — the DB change is authoritative
        logger.warning(
            "giveaway: audit emit failed for %s", mutation_type, exc_info=True
        )


__all__ = [
    "STATUS_CANCELLED",
    "STATUS_ENDED",
    "STATUS_RUNNING",
    "ALREADY_ENTERED",
    "CLOSED",
    "ENTERED",
    "Giveaway",
    "GiveawayError",
    "all_running",
    "attach_message",
    "create",
    "discard",
    "draw",
    "end_and_draw",
    "enter",
    "entry_count",
    "entry_ids",
    "finish",
    "get",
    "get_by_message",
    "leave",
    "record_winners",
    "running_for_guild",
    "validate_request",
]

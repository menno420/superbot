"""Swear jar service — the only path through which the jar's tallies change.

The swear jar counts members' swearing per server. The cog's message stage
hands each message's text here; this service:

1. Counts the jar's words in it (:func:`count_swears`), with the same matcher
   the prohibited-words filter uses (:func:`utils.text_obfuscation.count_occurrences`
   — leetspeak, look-alike letters and spaced-out letters count too; one
   occurrence counts once even when two listed words match it). Links,
   inline code, mentions and custom emoji are ignored.
2. Takes the server's fine, when it sets one, through
   :func:`services.economy_service.debit_in_txn` (audited there) in the **same
   transaction** as the tally, so coins are never taken without the jar
   showing them. A member is never pushed below zero: they pay what they have,
   up to the fine.
3. Adds to the member's tally (:mod:`utils.db.swearjar`) and, after commit,
   emits ``balance.changed`` (when a fine was paid) and the catalogued
   ``swearjar.counted`` event.

Emptying the jar (:func:`reset`) is a staff action: it is audited through
:func:`services.audit_events.emit_audit_action` and emits ``swearjar.reset``.

Only counts are stored and shown — never a word or a line a member wrote — so
the leaderboard can post anywhere without quoting a private channel.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4

from core.events import bus
from services import score_service
from services.swearjar_config import (
    MAX_HITS_PER_MESSAGE,
    SUBSYSTEM,
    SwearJarPolicy,
)
from utils.db import swearjar as db
from utils.text_obfuscation import count_masked, count_occurrences

logger = logging.getLogger("bot.swearjar_service")

# Event names — also listed in core/events_catalogue.KNOWN_EVENTS.
EVT_SWEARJAR_COUNTED = "swearjar.counted"
EVT_SWEARJAR_RESET = "swearjar.reset"
# The economy audit reason for a fine.
FINE_REASON = "swearjar:fine"

# Text the jar never reads: links, inline/fenced code, and Discord's
# <...> tokens (mentions, channels, roles, custom emoji, timestamps).
_IGNORED_SPANS = re.compile(r"```.*?```|`[^`]*`|https?://\S+|<[^<>\s]+>", re.DOTALL)


@dataclass(frozen=True)
class JarEntry:
    """What one counted message did to the jar."""

    hits: int
    coins_paid: int
    member_swears: int
    member_coins: int


@dataclass(frozen=True)
class JarTotals:
    swears: int
    coins: int
    members: int


@dataclass(frozen=True)
class MemberTally:
    user_id: int
    swears: int
    coins: int


def count_swears(content: str | None, words: tuple[str, ...]) -> int:
    """How many of ``words`` appear in ``content``, capped per message."""
    if not content or not words:
        return 0
    text = _IGNORED_SPANS.sub(" ", content)
    hits = count_occurrences(text, words) + count_masked(text, words)
    return min(hits, MAX_HITS_PER_MESSAGE)


async def _add_with_fine(
    guild_id: int,
    user_id: int,
    hits: int,
    amount: int,
) -> tuple[dict | None, int, int | None]:
    """Debit up to ``amount`` coins and add the tally in **one** transaction.

    Returns ``(row, paid, new_balance)``. The debit and the tally commit or
    roll back together, so a member never loses coins the jar does not show.
    The fine is capped at the balance (``try_debit_coins`` decides inside the
    transaction); a broke member is still counted.
    """
    from services import economy_service
    from utils import db as root_db

    async with root_db.transaction() as conn:
        paid, new_balance = 0, None
        balance = int(await root_db.get_coins(user_id, guild_id, conn=conn))
        take = min(balance, amount)
        if take > 0:
            try:
                new_balance = await economy_service.debit_in_txn(
                    conn,
                    guild_id,
                    user_id,
                    take,
                    reason=FINE_REASON,
                )
                paid = take
            except economy_service.InsufficientFundsError:
                pass  # spent meanwhile; nothing was written — count only
        row = await db.add(guild_id, user_id, swears=hits, coins=paid, conn=conn)
    return row, paid, new_balance


async def record(
    guild_id: int,
    user_id: int,
    hits: int,
    policy: SwearJarPolicy,
) -> JarEntry | None:
    """Add ``hits`` swears (and the fine, if any) to a member's tally."""
    if hits <= 0:
        return None
    hits = min(hits, MAX_HITS_PER_MESSAGE)
    paid, new_balance = 0, None
    if policy.fine > 0:
        try:
            row, paid, new_balance = await _add_with_fine(
                guild_id, user_id, hits, policy.fine * hits
            )
        except Exception:  # noqa: BLE001 — the fine rolled back; still count
            logger.warning(
                "swearjar: fine failed guild=%s user=%s",
                guild_id,
                user_id,
                exc_info=True,
            )
            paid, new_balance = 0, None
            row = await db.add(guild_id, user_id, swears=hits, coins=0)
    else:
        row = await db.add(guild_id, user_id, swears=hits, coins=0)
    entry = JarEntry(
        hits=hits,
        coins_paid=paid,
        member_swears=int(row["swears"]) if row else hits,
        member_coins=int(row["coins"]) if row else paid,
    )
    try:
        if paid:
            from services import economy_service

            # After commit, as every *_in_txn workflow does.
            await bus.emit(
                economy_service.EVT_BALANCE_CHANGED,
                guild_id=guild_id,
                user_id=user_id,
                delta=-paid,
                new_balance=new_balance,
                reason=FINE_REASON,
            )
        await bus.emit(
            EVT_SWEARJAR_COUNTED,
            guild_id=guild_id,
            user_id=user_id,
            hits=hits,
            coins_paid=paid,
        )
    except Exception:  # noqa: BLE001 — advisory events
        logger.debug("swearjar: counted event failed", exc_info=True)
    return entry


async def totals(guild_id: int) -> JarTotals:
    row = await db.totals(guild_id)
    return JarTotals(
        swears=int(row["swears"]),
        coins=int(row["coins"]),
        members=int(row["members"]),
    )


async def leaderboard(guild_id: int, limit: int = 10) -> list[MemberTally]:
    hidden = await score_service.hidden_members(guild_id)
    rows = await db.top(guild_id, limit + len(hidden))
    return [
        MemberTally(int(r["user_id"]), int(r["swears"]), int(r["coins"]))
        for r in rows
        if r["user_id"] not in hidden
    ][:limit]


async def member(guild_id: int, user_id: int) -> MemberTally:
    row = await db.get_member(guild_id, user_id)
    if row is None:
        return MemberTally(user_id, 0, 0)
    return MemberTally(user_id, int(row["swears"]), int(row["coins"]))


async def reset(
    guild_id: int,
    *,
    actor_id: int,
    user_id: int | None = None,
) -> int:
    """Empty one member's tally (``user_id``) or the whole jar.

    Returns how many swears were removed. Coins already paid are not refunded
    — the fine was a real debit, recorded in the economy audit log.
    """
    if user_id is not None:
        row = await db.delete_member(guild_id, user_id)
        removed = int(row["swears"]) if row else 0
        target = f"member:{user_id}"
    else:
        before = await db.totals(guild_id)
        await db.clear_guild(guild_id)
        removed = int(before["swears"])
        target = f"guild:{guild_id}"
    await _audit(guild_id, actor_id, target, removed)
    try:
        await bus.emit(
            EVT_SWEARJAR_RESET,
            guild_id=guild_id,
            user_id=user_id,
            actor_id=actor_id,
            removed=removed,
        )
    except Exception:  # noqa: BLE001 — advisory event
        logger.debug("swearjar: reset event failed", exc_info=True)
    return removed


async def _audit(guild_id: int, actor_id: int, target: str, removed: int) -> None:
    from services.audit_events import emit_audit_action

    try:
        await emit_audit_action(
            mutation_id=str(uuid4()),
            subsystem=SUBSYSTEM,
            mutation_type="swearjar.reset",
            target=target,
            scope="guild",
            guild_id=guild_id,
            prev_value=str(removed),
            new_value="0",
            actor_id=actor_id,
            actor_type="user",
            occurred_at=datetime.now(tz=timezone.utc),
        )
    except Exception:  # noqa: BLE001 — the DB change is authoritative
        logger.warning("swearjar: audit emit failed", exc_info=True)


__all__ = [
    "EVT_SWEARJAR_COUNTED",
    "EVT_SWEARJAR_RESET",
    "JarEntry",
    "JarTotals",
    "MemberTally",
    "count_swears",
    "leaderboard",
    "member",
    "record",
    "reset",
    "totals",
]

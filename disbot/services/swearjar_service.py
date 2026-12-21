"""Swear jar service — the only path through which the jar's tallies change.

The swear jar counts members' swearing per server. The cog's message stage
hands each message's text here; this service:

1. Counts the jar's words in it (:func:`count_swears`), with the same matcher
   the prohibited-words filter uses (:func:`utils.text_obfuscation.count_word_hits`
   — leetspeak, look-alike letters and spaced-out letters count too). Links,
   inline code, mentions and custom emoji are ignored.
2. Takes the server's fine, when it sets one, through
   :func:`services.economy_service.debit` (audited there). A member is never
   pushed below zero: they pay what they have, up to the fine.
3. Adds to the member's tally (:mod:`utils.db.swearjar`) and emits the
   catalogued ``swearjar.counted`` event.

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
from services.swearjar_config import (
    MAX_HITS_PER_MESSAGE,
    SUBSYSTEM,
    SwearJarPolicy,
)
from utils.db import swearjar as db
from utils.text_obfuscation import count_word_hits

logger = logging.getLogger("bot.swearjar_service")

# Event names — also listed in core/events_catalogue.KNOWN_EVENTS.
EVT_SWEARJAR_COUNTED = "swearjar.counted"
EVT_SWEARJAR_RESET = "swearjar.reset"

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
    total = sum(count_word_hits(text, words).values())
    return min(total, MAX_HITS_PER_MESSAGE)


async def _take_fine(guild_id: int, user_id: int, amount: int) -> int:
    """Debit up to ``amount`` coins; return what was actually taken."""
    if amount <= 0:
        return 0
    from services import economy_service
    from utils import db as root_db

    try:
        balance = await root_db.get_coins(user_id, guild_id)
        take = min(int(balance), amount)
        if take <= 0:
            return 0
        await economy_service.debit(
            guild_id,
            user_id,
            take,
            reason="swearjar:fine",
        )
        return take
    except economy_service.InsufficientFundsError:
        return 0  # spent between the read and the debit; the count still stands
    except Exception:  # noqa: BLE001 — a failed fine never loses the count
        logger.warning(
            "swearjar: fine failed guild=%s user=%s",
            guild_id,
            user_id,
            exc_info=True,
        )
        return 0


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
    paid = await _take_fine(guild_id, user_id, policy.fine * hits)
    row = await db.add(guild_id, user_id, swears=hits, coins=paid)
    entry = JarEntry(
        hits=hits,
        coins_paid=paid,
        member_swears=int(row["swears"]) if row else hits,
        member_coins=int(row["coins"]) if row else paid,
    )
    try:
        await bus.emit(
            EVT_SWEARJAR_COUNTED,
            guild_id=guild_id,
            user_id=user_id,
            hits=hits,
            coins_paid=paid,
        )
    except Exception:  # noqa: BLE001 — advisory event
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
    rows = await db.top(guild_id, limit)
    return [
        MemberTally(int(r["user_id"]), int(r["swears"]), int(r["coins"])) for r in rows
    ]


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

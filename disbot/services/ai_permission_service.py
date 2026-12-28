"""User-level permission glue for the AI natural-language stage.

There is no per-user AI policy table in this initiative — "user-level
checks" means XP-level lookup, cooldown identity, fresh-user
mention allowance, and audit actor identity. This service is the
thin layer that fetches those facts so the resolver and the stage
do not import ``services.xp_service`` directly.
"""

from __future__ import annotations

import logging
import time
from collections import defaultdict
from dataclasses import dataclass

import asyncpg

logger = logging.getLogger("bot.services.ai_permission")


@dataclass(frozen=True)
class UserPermissionSnapshot:
    user_id: int
    guild_id: int
    level: int
    is_fresh_user: bool


# Process-local cooldown tracker: per (guild_id, user_id) → last reply
# epoch seconds. Respect ADR-001 (no Redis-backed state) — this is
# in-memory only and resets on restart, which is acceptable for
# cooldown enforcement.
_LAST_REPLY_AT: dict[tuple[int, int], float] = defaultdict(float)
_FRESH_ALLOWANCE_USED: dict[tuple[int, int], int] = defaultdict(int)


# Pictures the AI looked at today: per member, and per server under user 0.
# A restart starts the day again, which is acceptable for a cost limit.
PICTURES_PER_MEMBER = 10
PICTURES_PER_SERVER = 50
_PICTURES_TODAY: dict[tuple[int, int], int] = defaultdict(int)
_pictures_day = ""


@dataclass
class PictureReservation:
    """Reserve before async downloads. Only decoded sources count, once per day."""

    guild_id: int
    user_id: int
    day: str
    granted: int
    reason: str
    _settled: bool = False

    def settle(self, seen: int) -> None:
        if self._settled or self.day != _pictures_day:
            return
        self._settled = True
        refund = self.granted - min(self.granted, max(0, seen))
        for key in ((self.guild_id, self.user_id), (self.guild_id, 0)):
            if key in _PICTURES_TODAY:
                _PICTURES_TODAY[key] = max(0, _PICTURES_TODAY[key] - refund)


def take_pictures(guild_id: int, user_id: int, wanted: int) -> int:
    """Immediately count all accepted pictures for callers with no download step."""
    return reserve_pictures(guild_id, user_id, wanted).granted


def reserve_pictures(guild_id: int, user_id: int, wanted: int) -> PictureReservation:
    """Hold both allowances synchronously so concurrent downloads cannot overspend."""
    global _pictures_day
    today = time.strftime("%Y-%m-%d", time.gmtime())
    if today != _pictures_day:
        _PICTURES_TODAY.clear()
        _pictures_day = today
    member, server = (guild_id, user_id), (guild_id, 0)
    granted = max(
        0,
        min(
            wanted,
            PICTURES_PER_MEMBER - _PICTURES_TODAY[member],
            PICTURES_PER_SERVER - _PICTURES_TODAY[server],
        ),
    )
    _PICTURES_TODAY[member] += granted
    _PICTURES_TODAY[server] += granted
    reason = ""
    if granted < wanted:
        reason = (
            "member_limit"
            if _PICTURES_TODAY[member] >= PICTURES_PER_MEMBER
            else "server_limit"
        )
    return PictureReservation(guild_id, user_id, today, granted, reason)


async def snapshot(guild_id: int, user_id: int) -> UserPermissionSnapshot:
    """Return the XP level + fresh-user marker for ``user_id``.

    The XP service is the canonical source for level lookups. A
    user with no XP row yet is treated as level 0 and ``is_fresh_user
    = True``; the cooldown / mention-allowance rules in the resolver
    decide whether that prevents a reply.

    Only real DB-layer failures are caught — programming errors
    (AttributeError, TypeError, ImportError, …) propagate so they
    surface during development rather than silently downgrading every
    permission check to "fresh user, level 0".
    """
    level = 0
    is_fresh = True
    try:
        from services import xp_service

        record = await xp_service.get_user_record(guild_id, user_id)
        if record is not None:
            level = record.level
            is_fresh = record.level == 0 and record.xp == 0
    except (asyncpg.PostgresError, ConnectionError, TimeoutError, OSError) as exc:
        logger.warning(
            "ai_permission_service: xp lookup failed guild=%s user=%s "
            "exc_type=%s; treating as fresh user (level=0)",
            guild_id,
            user_id,
            type(exc).__name__,
        )
    return UserPermissionSnapshot(
        user_id=user_id,
        guild_id=guild_id,
        level=level,
        is_fresh_user=is_fresh,
    )


def is_on_cooldown(guild_id: int, user_id: int, cooldown_seconds: int) -> bool:
    if cooldown_seconds <= 0:
        return False
    last = _LAST_REPLY_AT[(guild_id, user_id)]
    return (time.time() - last) < cooldown_seconds


def mark_reply_sent(guild_id: int, user_id: int) -> None:
    _LAST_REPLY_AT[(guild_id, user_id)] = time.time()


def fresh_allowance_remaining(
    guild_id: int,
    user_id: int,
    allowance: int,
) -> int:
    used = _FRESH_ALLOWANCE_USED[(guild_id, user_id)]
    return max(0, int(allowance) - used)


def consume_fresh_allowance(guild_id: int, user_id: int) -> None:
    _FRESH_ALLOWANCE_USED[(guild_id, user_id)] += 1


def forget_guild(guild_id: int) -> int:
    """Drop the process-local cooldown + fresh-allowance entries for
    ``guild_id``; return the number of entries removed.

    Called from :func:`guild_lifecycle.teardown` when the bot leaves a
    guild. Without it these ``(guild_id, user_id)``-keyed dicts grow
    unbounded across the bot's lifetime, and a re-invited guild inherits
    stale cooldown / mention-allowance state from before it left.
    """
    removed = 0
    for tracker in (_LAST_REPLY_AT, _FRESH_ALLOWANCE_USED, _PICTURES_TODAY):
        drop = [key for key in tracker if key[0] == guild_id]
        for key in drop:
            del tracker[key]
        removed += len(drop)
    return removed


def _reset_for_tests() -> None:
    _LAST_REPLY_AT.clear()
    _FRESH_ALLOWANCE_USED.clear()
    _PICTURES_TODAY.clear()


__all__ = [
    "PICTURES_PER_MEMBER",
    "PICTURES_PER_SERVER",
    "UserPermissionSnapshot",
    "consume_fresh_allowance",
    "forget_guild",
    "fresh_allowance_remaining",
    "is_on_cooldown",
    "mark_reply_sent",
    "snapshot",
    "reserve_pictures",
    "take_pictures",
]

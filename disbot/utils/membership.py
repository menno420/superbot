"""Tell one server membership from another by its join time.

Discord reports ``joined_at`` through several routes: the join event that fills
the member cache, the member lookup, and the copy sent with an interaction.
Seen live (Adventure Guild, 1 January 2027): a member who joined while the
worker was running was refused by their own role menu with "Membership
changed" until a restart reloaded the cache. Exact equality between two of
those routes is therefore not a safe test.

The tolerance never overrides a departure that was seen: once a member has left,
a later join time is a new membership however close it is.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

SAME_JOIN_TOLERANCE = timedelta(seconds=1)
# Differences this small are logged, to show how far Discord's routes drift.
_WORTH_LOGGING = timedelta(minutes=1)
_DEPARTURES_KEPT = 1000
#: ``(guild_id, user_id)`` to when this process last saw them leave.
_departed: dict[tuple[int, int], datetime] = {}


def note_departure(guild_id: int, user_id: int, at: datetime | None = None) -> None:
    """Remember that a membership ended, so no later join can pass for it."""
    _departed.pop((guild_id, user_id), None)
    _departed[(guild_id, user_id)] = at or datetime.now(timezone.utc)
    if len(_departed) > _DEPARTURES_KEPT:
        del _departed[next(iter(_departed))]


def same_membership(
    first: datetime | None,
    second: datetime | None,
    who: tuple[int, int],
) -> bool:
    """Whether two join times describe the same membership.

    A missing time matches only another missing time, and a time without a
    zone only an identical one. ``who`` is ``(guild_id, user_id)``.
    """
    if not isinstance(first, datetime) or not isinstance(second, datetime):
        return first == second
    if first.utcoffset() is None or second.utcoffset() is None:
        return first == second
    difference = abs(first - second)
    left = _departed.get(who)
    if difference and left is not None and left >= min(first, second):
        return False
    same = difference < SAME_JOIN_TOLERANCE
    if difference and difference < _WORTH_LOGGING:
        logger.info(
            "Join times differ by %.6fs (same membership: %s)",
            difference.total_seconds(),
            same,
        )
    return same

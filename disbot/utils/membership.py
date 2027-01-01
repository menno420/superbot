"""Tell one server membership from another by its join time.

Discord reports ``joined_at`` through several routes: the join event that fills
the member cache, the member lookup, and the copy sent with an interaction.
Seen live (Adventure Guild, 1 January 2027): a member who joined while the
worker was running was refused by their own role menu with "Membership
changed" until a restart reloaded the cache. Exact equality between two of
those routes is therefore not a safe test.

A real rejoin needs the member to leave and accept an invite again, which takes
far longer than the tolerance here.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

SAME_JOIN_TOLERANCE = timedelta(seconds=1)
# Differences this small are logged, to show how far Discord's routes drift.
_WORTH_LOGGING = timedelta(minutes=1)


def same_membership(first: datetime | None, second: datetime | None) -> bool:
    """Whether two join times describe the same membership.

    A missing time matches only another missing time, and a time without a
    zone only an identical one.
    """
    if not isinstance(first, datetime) or not isinstance(second, datetime):
        return first == second
    if first.utcoffset() is None or second.utcoffset() is None:
        return first == second
    difference = abs(first - second)
    same = difference < SAME_JOIN_TOLERANCE
    if difference and difference < _WORTH_LOGGING:
        logger.info(
            "Join times differ by %.6fs (same membership: %s)",
            difference.total_seconds(),
            same,
        )
    return same

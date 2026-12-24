"""What a server chose for its adventures, the paces, and the limits."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

SUBSYSTEM = "adventure"
DEFAULT_MEMBERS_CAN_START = True

MAX_PER_SERVER = 10  # going on at the same time
MAX_PER_MEMBER = 3

LOBBY_TIME = timedelta(minutes=30)
PAUSE_TIME = timedelta(days=14)


@dataclass(frozen=True)
class Pace:
    key: str
    label: str
    emoji: str
    turn: timedelta
    description: str


PACES: dict[str, Pace] = {
    p.key: p
    for p in (
        Pace(
            "live",
            "Together now",
            "⚡",
            timedelta(minutes=3),
            "3 minutes per turn",
        ),
        Pace(
            "relaxed",
            "Take your time",
            "🌙",
            timedelta(hours=24),
            "a day per turn, for when you are not online together",
        ),
    )
}


def pace_of(key: str) -> Pace:
    return PACES.get(key, PACES["live"])


async def members_can_start(guild_id: int) -> bool:
    from services.settings_resolution import resolve_value

    return bool(
        await resolve_value(
            guild_id,
            SUBSYSTEM,
            "members_can_start",
            DEFAULT_MEMBERS_CAN_START,
        ),
    )

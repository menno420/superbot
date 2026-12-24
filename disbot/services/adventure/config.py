"""What a server chose for its adventures, the paces, and the limits."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from services.ai_gateway import AITask, task_enabled
from utils.db import ai as ai_db

SUBSYSTEM = "adventure"
DEFAULT_MEMBERS_CAN_START = True
DEFAULT_AI_STORYTELLER = True  # the owner, Q-0279: "available on all servers"

MAX_PER_SERVER = 10  # going on at the same time
MAX_PER_MEMBER = 3

# AI calls. They cost money: raising these is the owner's decision (Q-0279).
AI_CALLS_PER_ADVENTURE = 60
AI_CALLS_PER_SERVER_A_DAY = 200
AI_STORY_TRIES_A_DAY = 3  # for one server
AI_STORIES_PER_SERVER = 12  # kept at the same time; a menu holds 25 with the others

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


async def storyteller_is_on(guild_id: int, task: AITask) -> bool:
    """Whether the AI may do this in adventures here: three switches.

    The bot's own, this server's AI switch and this server's setting for adventures.
    """
    from services.settings_resolution import resolve_value

    if not task_enabled(task):
        return False
    if not await resolve_value(
        guild_id,
        SUBSYSTEM,
        "ai_storyteller",
        DEFAULT_AI_STORYTELLER,
    ):
        return False
    # The gateway looks too; asking first keeps a refusal from counting as a call.
    return bool((await ai_db.get_guild_policy(guild_id) or {}).get("enabled"))

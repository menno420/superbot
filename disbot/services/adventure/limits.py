"""How much the AI may do for adventures in one server.

The usual numbers are in :mod:`services.adventure.config`. The AI costs the owner of
the bot money, so only the owner changes them (Q-0279, Q-0295), in ``/adventuremode``.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from config import is_platform_owner
from services.adventure.config import (
    AI_CALLS_PER_ADVENTURE,
    AI_CALLS_PER_SERVER_A_DAY,
    AI_STORIES_PER_SERVER,
    AI_STORY_TRIES_A_DAY,
)
from services.audit_events import emit_audit_action
from utils.db import adventure_limits as db


@dataclass(frozen=True)
class Limits:
    stories_a_day: int = AI_STORY_TRIES_A_DAY
    stories_kept: int = AI_STORIES_PER_SERVER
    texts_per_adventure: int = AI_CALLS_PER_ADVENTURE
    texts_a_day: int = AI_CALLS_PER_SERVER_A_DAY

    def words(self) -> str:
        return (
            f"New stories a day: **{self.stories_a_day}** · kept: "
            f"**{self.stories_kept}**\nAI texts for one adventure: "
            f"**{self.texts_per_adventure}** · for the server a day: "
            f"**{self.texts_a_day}**\n-# The owner of the bot can change these."
        )


DEFAULT = Limits()

#: What it is called, and the most that can be chosen. A list in Discord holds 25, and
#: the written stories are in it too.
FIELDS: dict[str, tuple[str, int]] = {
    "stories_a_day": ("New stories a day", 50),
    "stories_kept": ("Stories kept", 20),
    "texts_per_adventure": ("AI texts per adventure", 500),
    "texts_a_day": ("AI texts a day, whole server", 5000),
}


async def of_guild(guild_id: int) -> Limits:
    row = await db.get(guild_id) or {}
    return Limits(**{k: v for k, v in row.items() if k in FIELDS and v is not None})


async def choose(guild_id: int, values: Mapping[str, str], actor_id: int) -> None:
    """Save all four; raises ``ValueError`` with what to say."""
    if not is_platform_owner(actor_id):
        raise ValueError("Only the owner of the bot can change these.")
    new = {}
    for name, (label, most) in FIELDS.items():
        text = values[name].strip()
        if not (text.isascii() and text.isdigit() and int(text) <= most):
            raise ValueError(f"{label}: type a number from 0 to {most}.")
        new[name] = int(text)
    before = await of_guild(guild_id)
    if before == Limits(**new):
        return
    await db.put(guild_id, **new, actor_id=actor_id)
    await emit_audit_action(
        mutation_id=str(uuid.uuid4()),
        subsystem="adventure",
        mutation_type="set_adventure_ai_limits",
        target="adventure:ai_limits",
        scope="guild",
        guild_id=guild_id,
        prev_value=str(asdict(before)),
        new_value=str(new),
        actor_id=actor_id,
        actor_type="user",
        occurred_at=datetime.now(tz=timezone.utc),
    )


__all__ = ["DEFAULT", "FIELDS", "Limits", "choose", "of_guild"]

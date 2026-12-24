"""What a player's character is worth: gear and skills in one read."""

from __future__ import annotations

from utils import db
from utils.equipment import EffectiveStats
from utils.mining.character import character_stats


async def stats_of(user_id: int, guild_id: int) -> EffectiveStats:
    return character_stats(
        await db.get_equipment(str(user_id), guild_id),
        await db.get_skills(user_id, guild_id),
    )

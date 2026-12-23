"""Records of endless runs: the best one per member, game and level.

A game that has endless runs calls :func:`keep_best` while the run goes on, so
a restart costs nothing that was already reached. Its leaderboard is a
``RunProvider`` in :mod:`services.rank_providers`.
"""

from __future__ import annotations

import logging

from services.quiz.levels import Level
from utils.db import game_runs as db

logger = logging.getLogger("bot.game_run_service")

DEATHMATCH = "deathmatch"


async def keep_best(
    guild_id: int,
    user_id: int,
    game: str,
    level: Level,
    amount: int,
) -> bool:
    """Keep this run if it is the best; ``False`` when it could not be saved."""
    if amount <= 0 or not guild_id:
        return True
    try:
        await db.keep_best(guild_id, game, user_id, level.key, amount)
    except Exception:  # noqa: BLE001 — the run itself goes on
        logger.warning("runs: a %s run was not saved", game, exc_info=True)
        return False
    return True


async def best(guild_id: int, user_id: int, game: str) -> dict[int, int]:
    """A member's best run by level; empty when it cannot be read."""
    try:
        rows = await db.best(guild_id, game, user_id)
    except Exception:  # noqa: BLE001 — playing is possible without it
        logger.warning("runs: could not read the records", exc_info=True)
        return {}
    return {int(row["level"]): int(row["best"]) for row in rows}


def record_line(level: Level, amount: int, before: int, unit: str) -> str:
    """How a run compares with the best one before it."""
    if amount > before:
        was = f" It was {before}." if before else ""
        return f"🥇 **New record on {level.label}!**{was}"
    return f"Your record on {level.label}: {before} {unit}"


__all__ = ["DEATHMATCH", "best", "keep_best", "record_line"]

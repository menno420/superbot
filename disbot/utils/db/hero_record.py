"""Read-only queries over deeds that other features already store.

Nothing here writes, and nothing here is a second copy: every number is read from
the table of the feature that owns it. Every query is bound to one member in one
server.
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Any

from utils.db import pool


async def adventures(
    guild_id: int,
    user_id: int,
    *,
    hard_from: int,
) -> list[dict[str, Any]]:
    """The finished adventures this member was still part of at the end, per story
    and ending: how many, how many with somebody else, and how many at level
    *hard_from* or above.

    The same rule as the "endings you found" list in the adventure menu.
    """
    return await pool.fetchall(
        """
        SELECT story, ending, COUNT(*) AS times,
               COUNT(*) FILTER (WHERE with_others) AS together,
               COUNT(*) FILTER (WHERE level >= $3) AS hard
          FROM (
                SELECT a.story, a.ending, a.level,
                       EXISTS (
                           SELECT 1 FROM adventure_players o
                            WHERE o.adventure_id=a.id AND o.user_id<>$2
                              AND NOT o.is_gone
                       ) AS with_others
                  FROM adventures a
                  JOIN adventure_players p ON p.adventure_id=a.id
                 WHERE a.guild_id=$1 AND p.user_id=$2 AND NOT p.is_gone
                   AND a.status='finished'
               ) AS mine
         GROUP BY story, ending
         ORDER BY story, ending
        """,
        (guild_id, user_id, hard_from),
    )


async def counts(
    guild_id: int,
    user_id: int,
    *,
    fish: Collection[str],
    creatures: Collection[str],
) -> dict[str, int]:
    """Wins and collections from the other games, in one read.

    Only species in *fish* and *creatures* count, so a replaced catalogue never
    inflates a collection.
    """
    row = await pool.fetchone(
        """
        SELECT
            COALESCE((SELECT wins FROM deathmatch_stats
                       WHERE guild_id=$1 AND user_id=$2), 0) AS duel_wins,
            COALESCE((SELECT wins FROM creature_battle_record
                       WHERE guild_id=$1 AND user_id=$2), 0) AS battle_wins,
            (SELECT COUNT(*) FROM quiz_results r
               JOIN quiz_matches m ON m.id = r.match_id
              WHERE r.guild_id=$1 AND r.user_id=$2 AND r.won
                AND m.mode <> 'trivia') AS quiz_wins,
            (SELECT COUNT(*) FROM fishing_catch_log
              WHERE guild_id=$1 AND user_id=$2 AND count > 0
                AND species = ANY($3::text[])) AS fish_kinds,
            (SELECT COUNT(*) FROM creature_collection_log
              WHERE guild_id=$1 AND user_id=$2 AND count > 0
                AND creature = ANY($4::text[])) AS creature_kinds,
            COALESCE((SELECT MAX(best) FROM game_runs
                       WHERE guild_id=$1 AND user_id=$2
                         AND game='deathmatch'), 0) AS best_run
        """,
        (guild_id, user_id, list(fish), list(creatures)),
    )
    return {key: int(value) for key, value in dict(row).items()} if row else {}


__all__ = ["adventures", "counts"]

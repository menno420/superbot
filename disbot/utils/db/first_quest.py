"""Which steps of the first quest a member has done, read from the games' own rows.

Read-only. Every column below is written by the game that owns it; nothing is kept
for the quest itself. The rules are in :mod:`services.first_quest`.

* hero: a character was chosen, or the member came in through the start for new
  members (where staying a Wanderer is a choice too);
* mine: ore in the scorebook, or a cell of the mine that was dug. Chopping wood
  is neither;
* fish / creature: something in the catch log;
* fight: a finished adventure, a duel or creature battle against a member, or an
  opponent beaten in an endless run. The single "Fight bot" duel records nothing.
"""

from __future__ import annotations

from utils.db import pool

_SQL = """
SELECT
    EXISTS (SELECT 1 FROM player_characters
             WHERE user_id=$1 AND guild_id=$2 AND changes > 0)
    OR EXISTS (SELECT 1 FROM adventurers WHERE guild_id=$2 AND user_id=$1)
        AS hero,
    EXISTS (SELECT 1 FROM score_totals
             WHERE guild_id=$2 AND stat='ores' AND user_id=$1 AND amount > 0)
    OR EXISTS (SELECT 1 FROM mining_discovered
                WHERE user_id=$3 AND guild_id=$2)
        AS mine,
    EXISTS (SELECT 1 FROM fishing_catch_log
             WHERE user_id=$1 AND guild_id=$2 AND count > 0)
        AS fish,
    EXISTS (SELECT 1 FROM creature_collection_log
             WHERE user_id=$1 AND guild_id=$2 AND count > 0)
        AS catch,
    EXISTS (SELECT 1 FROM adventure_players p
              JOIN adventures a ON a.id = p.adventure_id
             WHERE p.user_id=$1 AND a.guild_id=$2
               AND NOT p.is_gone AND a.status='finished')
    OR EXISTS (SELECT 1 FROM deathmatch_stats
                WHERE user_id=$1 AND guild_id=$2 AND wins + losses > 0)
    OR EXISTS (SELECT 1 FROM game_xp
                WHERE user_id=$1 AND guild_id=$2 AND game='duel' AND xp > 0)
    OR EXISTS (SELECT 1 FROM creature_battle_record
                WHERE user_id=$1 AND guild_id=$2 AND wins + losses > 0)
    OR EXISTS (SELECT 1 FROM game_runs
                WHERE guild_id=$2 AND game='deathmatch' AND user_id=$1)
        AS fight
"""


async def steps_done(user_id: int, guild_id: int) -> frozenset[str]:
    """The keys of the steps this member has done in this server."""
    # The mining tables keep the member's id as text.
    row = await pool.fetchone(_SQL, (user_id, guild_id, str(user_id)))
    return frozenset(key for key, done in dict(row or {}).items() if done)

-- Migration 116: the scorebook, one place for everything members score.
--
-- Two tables, always written together by one statement (utils/db/scores.py):
--
--   * score_totals: all time, one row per member, stat and detail
--   * score_days:   the same per UTC day, for "this week" and "this month"
--
-- ``stat`` says what was scored (messages, fish, quiz), ``detail`` which one
-- (a species, a topic, a job; empty when there is nothing to split).
--
-- The totals start from what the features already counted. Days start empty:
-- nobody wrote down when the old scores were made. Written only through
-- services/score_service.py. Rollback: drop both tables (deploy the code that
-- stops using them first); no other table depends on them.

CREATE TABLE IF NOT EXISTS score_totals (
    guild_id  BIGINT  NOT NULL,
    stat      TEXT    NOT NULL,
    detail    TEXT    NOT NULL DEFAULT '',
    user_id   BIGINT  NOT NULL,
    amount    BIGINT  NOT NULL,
    PRIMARY KEY (guild_id, stat, detail, user_id)
);

CREATE TABLE IF NOT EXISTS score_days (
    guild_id  BIGINT  NOT NULL,
    stat      TEXT    NOT NULL,
    day       DATE    NOT NULL,
    detail    TEXT    NOT NULL DEFAULT '',
    user_id   BIGINT  NOT NULL,
    amount    BIGINT  NOT NULL,
    PRIMARY KEY (guild_id, stat, day, detail, user_id)
);

CREATE INDEX IF NOT EXISTS idx_score_days_day ON score_days (day);

INSERT INTO score_totals (guild_id, stat, user_id, amount)
SELECT guild_id, 'xp', user_id, xp FROM xp WHERE xp > 0 AND guild_id <> 0
ON CONFLICT DO NOTHING;

-- xp.messages also went up with every work shift, so those come off again.
INSERT INTO score_totals (guild_id, stat, user_id, amount)
SELECT x.guild_id, 'messages', x.user_id, x.messages - COALESCE(j.worked, 0)
  FROM xp x
  LEFT JOIN (SELECT guild_id, user_id, SUM(times_worked) AS worked
               FROM job_progress GROUP BY guild_id, user_id) j
    ON j.guild_id = x.guild_id AND j.user_id = x.user_id
 WHERE x.messages - COALESCE(j.worked, 0) > 0 AND x.guild_id <> 0
ON CONFLICT DO NOTHING;

INSERT INTO score_totals (guild_id, stat, detail, user_id, amount)
SELECT guild_id, 'jobs', job_name, user_id, times_worked
  FROM job_progress WHERE times_worked > 0 AND guild_id <> 0
ON CONFLICT DO NOTHING;

INSERT INTO score_totals (guild_id, stat, detail, user_id, amount)
SELECT guild_id, 'game_xp', game, user_id, xp
  FROM game_xp WHERE xp > 0 AND guild_id <> 0
ON CONFLICT DO NOTHING;

INSERT INTO score_totals (guild_id, stat, detail, user_id, amount)
SELECT guild_id, 'fish', species, user_id, count
  FROM fishing_catch_log WHERE count > 0 AND guild_id <> 0
ON CONFLICT DO NOTHING;

INSERT INTO score_totals (guild_id, stat, detail, user_id, amount)
SELECT guild_id, 'creatures', creature, user_id, count
  FROM creature_collection_log WHERE count > 0 AND guild_id <> 0
ON CONFLICT DO NOTHING;

INSERT INTO score_totals (guild_id, stat, user_id, amount)
SELECT guild_id, 'battles', user_id, wins
  FROM creature_battle_record WHERE wins > 0 AND guild_id <> 0
ON CONFLICT DO NOTHING;

INSERT INTO score_totals (guild_id, stat, user_id, amount)
SELECT guild_id, 'deathmatch', user_id, wins
  FROM deathmatch_stats WHERE wins > 0 AND guild_id <> 0
ON CONFLICT DO NOTHING;

INSERT INTO score_totals (guild_id, stat, user_id, amount)
SELECT guild_id, 'rps', user_id, wins
  FROM rps_players WHERE wins > 0 AND guild_id <> 0
ON CONFLICT DO NOTHING;

INSERT INTO score_totals (guild_id, stat, user_id, amount)
SELECT guild_id, 'karma', user_id, karma_points
  FROM karma WHERE karma_points > 0 AND guild_id <> 0
ON CONFLICT DO NOTHING;

INSERT INTO score_totals (guild_id, stat, detail, user_id, amount)
SELECT guild_id, 'quiz', topic, user_id, correct
  FROM quiz_scores WHERE correct > 0 AND guild_id <> 0
ON CONFLICT DO NOTHING;

-- Nobody counted mined ore before, so what a member still has is the start.
INSERT INTO score_totals (guild_id, stat, detail, user_id, amount)
SELECT guild_id, 'ores', item_name, user_id::bigint, SUM(quantity)
  FROM (SELECT guild_id, user_id, item_name, quantity FROM mining_inventory
        UNION ALL
        SELECT guild_id, user_id, item_name, quantity FROM mining_vault) held
 WHERE item_name IN ('stone', 'bronze', 'iron', 'silver', 'gold', 'diamond')
   AND quantity > 0 AND guild_id <> 0 AND user_id ~ '^[0-9]{1,19}$'
 GROUP BY guild_id, item_name, user_id
ON CONFLICT DO NOTHING;

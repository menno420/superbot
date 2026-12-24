-- Migration 123: characters and their stats (`player_characters`, `player_stats`).
--
-- `player_characters` holds the character a member chose; no row is the Wanderer.
-- `changes` counts choices: the first is free, later ones cost coins.
--
-- `player_stats` holds what a member learned per stat, in hundredths of an XP
-- (utils/characters.py). A character's lead is not stored, so changing character
-- can't be used to collect leads.
--
-- XP that was already earned becomes stats once, per game, as the game trains now.
-- user_id is BIGINT like game_xp and player_skills. The write boundary is
-- services/character_service.py; CRUD lives in utils/db/games/player_characters.py.
-- Rollback: deploy the older code first, then drop both tables.

CREATE TABLE IF NOT EXISTS player_characters (
    user_id     BIGINT      NOT NULL,
    guild_id    BIGINT      NOT NULL,
    character   TEXT        NOT NULL,
    changes     INTEGER     NOT NULL DEFAULT 1,
    chosen_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, guild_id)
);

CREATE TABLE IF NOT EXISTS player_stats (
    user_id     BIGINT      NOT NULL,
    guild_id    BIGINT      NOT NULL,
    stat        TEXT        NOT NULL,
    points      BIGINT      NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, guild_id, stat)
);

INSERT INTO player_stats (user_id, guild_id, stat, points)
SELECT x.user_id, x.guild_id, m.stat, SUM(x.xp * m.share)::BIGINT
FROM game_xp x
JOIN (VALUES
    ('mining',   'strength', 80),
    ('mining',   'magic',    10),
    ('mining',   'luck',     10),
    ('crafting', 'wits',     100),
    ('fishing',  'agility',  75),
    ('fishing',  'luck',     25),
    ('creature', 'heart',    50),
    ('creature', 'magic',    50),
    ('farm',     'heart',    100),
    ('quiz',     'wits',     100)
) AS m (game, stat, share) ON m.game = x.game
GROUP BY x.user_id, x.guild_id, m.stat
HAVING SUM(x.xp * m.share) > 0
ON CONFLICT DO NOTHING;

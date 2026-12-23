-- Migration 120: best runs (`game_runs`).
--
-- An endless run is about how far somebody gets. This keeps the best one per
-- member, game and level (1 Easy, 2 Normal, 3 Hard); `game` is the subsystem.
-- The quiz has its own rows for this (119), because it stores every quiz.
--
-- Written only through services/game_run_service.py. Rollback: deploy the older
-- code first, then drop the table.

CREATE TABLE IF NOT EXISTS game_runs (
    guild_id  BIGINT   NOT NULL,
    game      TEXT     NOT NULL,
    user_id   BIGINT   NOT NULL,
    level     SMALLINT NOT NULL,
    best      INTEGER  NOT NULL CHECK (best > 0),
    PRIMARY KEY (guild_id, game, user_id, level)
);

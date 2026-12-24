-- Migration 124: the skill trees (`learned_skills`).
--
-- One row per skill somebody learned (utils/skill_trees.py): how often, and for a
-- move whether they take it along into fights.
--
-- Points come from levels and are never stored, so everybody gets the points back
-- that they spent on the four old branches. Those rows stay in `player_skills`,
-- which nothing reads any more; a later migration can drop it.
-- The write boundary is services/skill_service.py (and character_service when a
-- change of character gives the points back); CRUD is utils/db/games/player_skills.py.
-- Rollback: deploy the older code first, then drop this table.

CREATE TABLE IF NOT EXISTS learned_skills (
    user_id     BIGINT      NOT NULL,
    guild_id    BIGINT      NOT NULL,
    skill       TEXT        NOT NULL,
    rank        INTEGER     NOT NULL,
    taken       BOOLEAN     NOT NULL DEFAULT FALSE,
    learned_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, guild_id, skill)
);

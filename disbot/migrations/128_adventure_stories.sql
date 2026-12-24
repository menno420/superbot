-- Migration 128: adventures that an AI wrote for one server.
--
-- `adventure_stories.body` is a story in the format of disbot/data/adventure/*.json.
-- It passed the story check, the safety check and the simulator before it was kept,
-- and never changes after that. `adventure_ai_usage.stories` counts the stories one
-- server asked for on one day (UTC).
--
-- The write boundary is services/adventure/library.py; CRUD primitives live in
-- utils/db/adventure_stories.py; per-guild teardown is in
-- guild_lifecycle.py::_teardown_adventures. Rollback: deploy the older code first,
-- then drop the table and the column.

CREATE TABLE IF NOT EXISTS adventure_stories (
    id          BIGSERIAL    PRIMARY KEY,
    guild_id    BIGINT       NOT NULL,
    body        JSONB        NOT NULL,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_adventure_stories_guild
    ON adventure_stories (guild_id);

ALTER TABLE adventure_ai_usage ADD COLUMN IF NOT EXISTS stories INTEGER NOT NULL DEFAULT 0;

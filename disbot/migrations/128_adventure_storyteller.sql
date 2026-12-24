-- Migration 128: what the AI storyteller tells, and its limits.
--
-- `adventure_turns.told` is the AI's own words for that turn; NULL means the
-- written text is shown. `adventures.ai_calls` counts the AI calls of one
-- adventure and `adventure_ai_usage` those of one server on one day (UTC). A call
-- is counted before it is made, so a crash can only cost calls, never a limit.
--
-- The write boundary is services/adventure_service.py; CRUD primitives live in
-- utils/db/adventure.py, per-guild teardown too. Rollback: deploy the older code
-- first, then drop the two columns and the table.

ALTER TABLE adventure_turns ADD COLUMN IF NOT EXISTS told TEXT;

ALTER TABLE adventures ADD COLUMN IF NOT EXISTS ai_calls INTEGER NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS adventure_ai_usage (
    guild_id  BIGINT   NOT NULL,
    day       DATE     NOT NULL,
    calls     INTEGER  NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, day)
);

-- Migration 131: backgrounds a server had made by the AI.
--
-- At most three for each server (services/server_background_service.py). A row never
-- changes, so its number names one picture for ever and can be cached.
--
-- CRUD in utils/db/server_backgrounds.py. Rollback: deploy the older code, drop the
-- table; a style that names a missing picture counts as the standard one.

CREATE TABLE IF NOT EXISTS server_backgrounds (
    background_id BIGSERIAL   PRIMARY KEY,
    guild_id      BIGINT      NOT NULL,
    name          TEXT        NOT NULL CHECK (char_length(name) BETWEEN 1 AND 40),
    image         BYTEA       NOT NULL,
    made_by       BIGINT      NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS server_backgrounds_guild ON server_backgrounds (guild_id);

-- Migration 145: an adventure mode for one channel.
--
-- One row is one choice that a channel has of its own: `story_mode` or
-- `picture_level`. No row means: the same as the server (guild_settings). A thread
-- follows its channel, so `adventures.mode_channel_id` keeps which channel that was
-- for an adventure that was started in a thread. NULL: from before this migration; the
-- cog fills it in when it starts.
--
-- The write boundary is services/adventure/places.py; CRUD primitives live in
-- utils/db/adventure_places.py; per-guild teardown is in
-- guild_lifecycle.py::_teardown_adventures. Rollback: the older code follows the
-- server everywhere, so first choose a server mode that suits every channel; then
-- deploy it and drop the table and the column.

CREATE TABLE IF NOT EXISTS adventure_channel_modes (
    guild_id   BIGINT      NOT NULL,
    channel_id BIGINT      NOT NULL,
    name       TEXT        NOT NULL CHECK (name IN ('story_mode', 'picture_level')),
    value      TEXT        NOT NULL,
    actor_id   BIGINT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, channel_id, name)
);

ALTER TABLE adventures ADD COLUMN IF NOT EXISTS mode_channel_id BIGINT;

-- What the owner of the bot allows one server; no row, or NULL, is the usual limit in
-- services/adventure/config.py. Written by services/adventure/limits.py only.
CREATE TABLE IF NOT EXISTS adventure_ai_limits (
    guild_id             BIGINT      PRIMARY KEY,
    stories_a_day        INTEGER,
    stories_kept         INTEGER,
    texts_per_adventure  INTEGER,
    texts_a_day          INTEGER,
    actor_id             BIGINT,
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

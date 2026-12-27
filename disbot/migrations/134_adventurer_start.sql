-- Migration 134: the start for new members.
--
-- adventurer_start: what staff chose per server, and whether it is on.
-- adventurer_start_channels: a changed channel's exact permissions from before
--   the first change (overwrites), and what was written since (written: target id
--   to its View Channel value). done is false while a channel is half changed.
-- adventurers: who chose a character at the start. A later reward belongs on this
--   row, so that leaving and coming back never pays twice.
--
-- The write boundary is services/adventurer_start.py; CRUD primitives live in
-- utils/db/adventurer_start.py. Per-guild teardown: guild_lifecycle.py. Rollback:
-- undo the start in each server first (the saved permissions live here), then
-- drop the tables.

CREATE TABLE IF NOT EXISTS adventurer_start (
    guild_id           BIGINT   PRIMARY KEY,
    start_channel_id   BIGINT,
    role_id            BIGINT,
    visible_ids        BIGINT[] NOT NULL DEFAULT '{}',
    open_ids           BIGINT[] NOT NULL DEFAULT '{}',
    is_on              BOOLEAN  NOT NULL DEFAULT FALSE,
    message_channel_id BIGINT,
    message_id         BIGINT
);

CREATE TABLE IF NOT EXISTS adventurer_start_channels (
    guild_id   BIGINT      NOT NULL,
    channel_id BIGINT      NOT NULL,
    overwrites JSONB       NOT NULL,
    written    JSONB       NOT NULL,
    done       BOOLEAN     NOT NULL DEFAULT FALSE,
    saved_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, channel_id)
);

CREATE TABLE IF NOT EXISTS adventurers (
    guild_id  BIGINT      NOT NULL,
    user_id   BIGINT      NOT NULL,
    chosen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, user_id)
);

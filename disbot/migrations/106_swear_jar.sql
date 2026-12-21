-- Migration 106: swear jar tallies (`swear_jar`).
--
-- The swear jar counts each member's swearing per server: one row per member
-- who has sworn at least once while the jar was on. `swears` is the running
-- count; `coins` is what the member has paid into the jar when the server sets
-- a fine (0 when it does not). The server's jar total is SUM over its rows.
--
-- Only counts are stored — never the words or the messages — so the jar can
-- show a leaderboard without quoting anything a member wrote.
--
-- The write boundary is services/swearjar_service.py; CRUD primitives live in
-- utils/db/swearjar.py; per-guild teardown is wired in
-- guild_lifecycle.py::_teardown_swear_jar. Rollback by dropping the table (no
-- readers exist outside those modules).

CREATE TABLE IF NOT EXISTS swear_jar (
    guild_id  BIGINT      NOT NULL,
    user_id   BIGINT      NOT NULL,
    swears    INTEGER     NOT NULL DEFAULT 0,
    coins     BIGINT      NOT NULL DEFAULT 0,
    last_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, user_id)
);

-- The leaderboard reads a guild's rows by count, highest first.
CREATE INDEX IF NOT EXISTS idx_swear_jar_guild_swears
    ON swear_jar (guild_id, swears DESC);

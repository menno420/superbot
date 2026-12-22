-- Migration 112: BTD6 keys that members asked the bot to remember.
--
-- One row per member, for every server alike: the key belongs to their game
-- account. Only written when the member presses "Remember my key", and the row
-- is deleted outright by "Forget my key". It has its own table because
-- user_preferences copies every value to an audit table, where a forgotten key
-- would live on. Written only by services/btd6_profile_service. Rollback: drop
-- the table (deploy the code that stops reading it first).

CREATE TABLE IF NOT EXISTS btd6_player_keys (
    user_id     BIGINT PRIMARY KEY,
    player_key  TEXT NOT NULL,
    saved_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

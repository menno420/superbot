-- Migration 141: named lists of blocked words, next to the one in prohibited_words.
--
-- One row is one list: its words, whether it works for the whole server, what happens to
-- a message, and the server's own line for the member. Where a list works per channel is
-- in command_routing_policy as "filter:list:<id>", and its own action there in
-- filter_place_values as "list:<id>_action", as for every other filter. Those rows stay
-- when a list is deleted: an undo puts the list back under the same id.
--
-- Written by services/word_lists.py. Rollback: drop the table.

CREATE TABLE IF NOT EXISTS word_lists (
    id          BIGSERIAL   PRIMARY KEY,
    guild_id    BIGINT      NOT NULL,
    name        TEXT        NOT NULL,
    words       TEXT[]      NOT NULL DEFAULT '{}',
    enabled     BOOLEAN     NOT NULL DEFAULT FALSE,
    action      TEXT        NOT NULL DEFAULT 'remove'
                            CHECK (action IN ('warn', 'remove', 'staff')),
    member_text TEXT        NOT NULL DEFAULT '',
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_word_lists_name ON word_lists (guild_id, LOWER(name));

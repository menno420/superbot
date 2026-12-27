-- Migration 138: an action or a number of an automatic filter, for one place.
--
-- One row is one setting that a channel or category has of its own, such as
-- spam_count = 10 in a busy channel. No row means: the same as the category, or as the
-- server (guild_settings). Whether a filter works in a place at all is in
-- command_routing_policy, not here.
--
-- The write boundary is services/filter_places.py; CRUD primitives live in
-- utils/db/filter_places.py. Rollback: drop the table; every channel then follows the
-- server again.

CREATE TABLE IF NOT EXISTS filter_place_values (
    guild_id   BIGINT      NOT NULL,
    scope_type TEXT        NOT NULL CHECK (scope_type IN ('channel', 'category')),
    scope_id   BIGINT      NOT NULL,
    name       TEXT        NOT NULL,
    value      TEXT        NOT NULL,
    actor_id   BIGINT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, scope_type, scope_id, name)
);

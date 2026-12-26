-- Migration 136: a portrait a member had drawn for their own SuperBot card.
--
-- One for each member and server (services/portrait_service.py), without the words it was
-- made from. ``reported_by`` hides it from others until staff decide.
--
-- CRUD in utils/db/member_portraits.py. Rollback: deploy the older code, drop the table;
-- a card without a portrait shows the Discord picture.

CREATE TABLE IF NOT EXISTS member_portraits (
    guild_id    BIGINT      NOT NULL,
    user_id     BIGINT      NOT NULL,
    image       BYTEA       NOT NULL,
    reported_by BIGINT,
    made_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, user_id)
);

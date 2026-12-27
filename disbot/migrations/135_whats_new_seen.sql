-- Migration 135: which news about SuperBot a server has had.
--
-- One row for each piece of news and server. A row is written before the message is
-- sent, so two bots side by side during an update never post the same news twice.
-- posted_on is empty for news that was not posted: older than the choice for a
-- channel, or only for staff while the channel is for everyone.
--
-- CRUD in utils/db/whats_new.py. Rollback: deploy the older code, drop the table.

CREATE TABLE IF NOT EXISTS whats_new_seen (
    guild_id  BIGINT NOT NULL,
    entry_key TEXT   NOT NULL CHECK (char_length(entry_key) BETWEEN 1 AND 200),
    posted_on DATE,
    PRIMARY KEY (guild_id, entry_key)
);

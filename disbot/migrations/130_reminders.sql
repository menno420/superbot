-- Migration 130: reminders that survive a restart of the bot.
--
-- One row is one `!remind` that still has to go out. The row is deleted when the
-- reminder is taken to be sent, so nothing somebody wrote stays behind.
--
-- The write boundary is services/reminder_service.py; CRUD primitives live in
-- utils/db/reminders.py, per-guild teardown too. Rollback: deploy the older code
-- first, then drop the table.

CREATE TABLE IF NOT EXISTS reminders (
    reminder_id BIGSERIAL    PRIMARY KEY,
    guild_id    BIGINT,
    channel_id  BIGINT       NOT NULL,
    user_id     BIGINT       NOT NULL,
    due_at      TIMESTAMPTZ  NOT NULL,
    message     TEXT         NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_reminders_due ON reminders (due_at);
CREATE INDEX IF NOT EXISTS idx_reminders_user ON reminders (user_id);

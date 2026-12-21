-- Migration 105: uwulock persistence (`uwulock_locks`).
--
-- `/uwulock add @member [minutes]` makes the bot rewrite that member's
-- messages in uwu style (delete + webhook repost under their name) until the
-- lock expires. The lock's deadline is persisted so a restart / cog reload
-- neither frees the member early nor locks them forever: a boot-time
-- reconcile sweep ends every lock whose deadline already passed (posting the
-- recap) and reschedules the rest — the proof_channel_locks pattern (104).
--
-- `message_count`, `top_line` and `top_score` back the end-of-lock recap
-- ("sent 23 messages · most unhinged line: …"); they are updated once per
-- rewritten message. `channel_id` is where the lock was added — the recap is
-- posted there.
--
-- The write boundary is services/uwulock_service.py; CRUD primitives live in
-- utils/db/uwulock.py; per-guild teardown is wired in
-- guild_lifecycle.py::_teardown_uwulock_locks. One lock per member
-- (PK guild_id, user_id) — re-locking replaces the deadline and keeps the
-- running recap counters. Rollback by dropping the table (no readers exist
-- outside those modules).

CREATE TABLE IF NOT EXISTS uwulock_locks (
    guild_id      BIGINT      NOT NULL,
    user_id       BIGINT      NOT NULL,
    locked_by     BIGINT      NOT NULL,
    channel_id    BIGINT      NOT NULL,
    unlock_at     TIMESTAMPTZ NOT NULL,
    locked_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    message_count INTEGER     NOT NULL DEFAULT 0,
    top_line      TEXT        NOT NULL DEFAULT '',
    top_score     INTEGER     NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);

-- The boot reconcile sweep scans by deadline (expired-first).
CREATE INDEX IF NOT EXISTS idx_uwulock_locks_unlock_at
    ON uwulock_locks (unlock_at);

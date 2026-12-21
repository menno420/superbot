-- Migration 107: uwulock speech styles (`uwulock_locks.style`).
--
-- Uwulock v2 lets a lock rewrite a member's messages in a chosen style —
-- `uwu` (the v1 behaviour), `pirate` or `gangster` (utils/speech_styles.py is
-- the registry). Existing rows were all uwu locks, so the column defaults to
-- 'uwu' and v1 rows read back unchanged. Unknown values read as uwu
-- (speech_styles.get_style), so removing a style later never breaks a lock.
--
-- Forward-only and idempotent. Rollback: drop the column (v1 code ignores it).

ALTER TABLE uwulock_locks
    ADD COLUMN IF NOT EXISTS style TEXT NOT NULL DEFAULT 'uwu';

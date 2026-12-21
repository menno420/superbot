-- Migration 108: giveaways (`giveaways`, `giveaway_entries`).
--
-- A giveaway is a staff-posted message with an Enter button. Members click to
-- enter; when the time runs out the bot draws the winners at random from the
-- entries and — when the server turns it on — grants them the proof channel
-- (the prize-claim channel `+prize` already manages).
--
-- `giveaways` holds one row per giveaway. `status` moves running → ended or
-- running → cancelled, once: the end path flips it with
-- `UPDATE … WHERE status = 'running'`, so a timer and a staff `/giveaway end`
-- racing each other draw only once. `winner_ids` is every member ever drawn
-- (rerolls append), so a reroll never picks the same member twice.
--
-- `giveaway_entries` holds one row per member who entered. Only ids are
-- stored, never a message or anything a member wrote.
--
-- The write boundary is services/giveaway_service.py; CRUD primitives live in
-- utils/db/giveaways.py; per-guild teardown is wired in
-- guild_lifecycle.py::_teardown_giveaways. Rollback by dropping both tables
-- (no readers exist outside those modules).

CREATE TABLE IF NOT EXISTS giveaways (
    id               BIGSERIAL    PRIMARY KEY,
    guild_id         BIGINT       NOT NULL,
    channel_id       BIGINT       NOT NULL,
    message_id       BIGINT       UNIQUE,
    host_id          BIGINT       NOT NULL,
    prize            TEXT         NOT NULL,
    winners_count    SMALLINT     NOT NULL,
    required_role_id BIGINT,
    ends_at          TIMESTAMPTZ  NOT NULL,
    status           TEXT         NOT NULL DEFAULT 'running',
    winner_ids       BIGINT[]     NOT NULL DEFAULT '{}',
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    ended_at         TIMESTAMPTZ,
    CONSTRAINT giveaways_status_check
        CHECK (status IN ('running', 'ended', 'cancelled')),
    CONSTRAINT giveaways_winners_count_check
        CHECK (winners_count BETWEEN 1 AND 20)
);

-- The boot sweep reads every running giveaway; /giveaway list reads a guild's.
CREATE INDEX IF NOT EXISTS idx_giveaways_running
    ON giveaways (guild_id, ends_at)
    WHERE status = 'running';

CREATE TABLE IF NOT EXISTS giveaway_entries (
    giveaway_id BIGINT      NOT NULL REFERENCES giveaways (id) ON DELETE CASCADE,
    user_id     BIGINT      NOT NULL,
    entered_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (giveaway_id, user_id)
);

-- Migration 113: event sign-ups (`event_signups`, `event_signup_answers`).
--
-- A sign-up is a staff-posted message with two to five answer buttons. Each
-- member has one answer and may change it until the sign-up closes; the
-- message shows a live count per answer.
--
-- `event_signups` holds one row per sign-up. `options` is the ordered list of
-- answers: [{"label": str, "emoji": str|null, "share": int}], where `share` is
-- how much of one player's goal somebody with that answer is expected to do
-- (0-100). The three goal columns are set together or not at all; with them
-- the message also shows how much of the event the team can expect to finish.
-- `closes_at` NULL means "until staff close it". `status` moves open -> closed
-- once.
--
-- `event_signup_answers` holds one row per member who answered: ids and the
-- answer's position, never anything a member wrote.
--
-- The write boundary is services/event_signup_service.py; CRUD primitives live
-- in utils/db/event_signups.py; per-guild teardown is wired in
-- guild_lifecycle.py::_teardown_event_signups. Rollback by dropping both
-- tables (no readers exist outside those modules).

CREATE TABLE IF NOT EXISTS event_signups (
    id          BIGSERIAL    PRIMARY KEY,
    guild_id    BIGINT       NOT NULL,
    channel_id  BIGINT       NOT NULL,
    message_id  BIGINT       UNIQUE,
    host_id     BIGINT       NOT NULL,
    title       TEXT         NOT NULL,
    details     TEXT         NOT NULL DEFAULT '',
    options     JSONB        NOT NULL,
    goal_total  INTEGER,
    goal_each   INTEGER,
    team_size   SMALLINT,
    closes_at   TIMESTAMPTZ,
    status      TEXT         NOT NULL DEFAULT 'open',
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    closed_at   TIMESTAMPTZ,
    CONSTRAINT event_signups_status_check
        CHECK (status IN ('open', 'closed')),
    CONSTRAINT event_signups_goal_check
        CHECK (
            (goal_total IS NULL AND goal_each IS NULL AND team_size IS NULL)
            OR (goal_total IS NOT NULL AND goal_each IS NOT NULL
                AND team_size IS NOT NULL
                AND goal_total > 0 AND goal_each > 0 AND team_size > 0)
        )
);

-- The boot sweep reads every open sign-up; the panel reads a guild's.
CREATE INDEX IF NOT EXISTS idx_event_signups_open
    ON event_signups (guild_id, id)
    WHERE status = 'open';

CREATE TABLE IF NOT EXISTS event_signup_answers (
    signup_id    BIGINT      NOT NULL REFERENCES event_signups (id) ON DELETE CASCADE,
    user_id      BIGINT      NOT NULL,
    option_index SMALLINT    NOT NULL CHECK (option_index BETWEEN 0 AND 4),
    answered_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (signup_id, user_id)
);

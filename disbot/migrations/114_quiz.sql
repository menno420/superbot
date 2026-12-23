-- Migration 114: quizzes (`quiz_matches`, `quiz_results`, `quiz_scores`).
--
-- `quiz_matches` holds one row per quiz. A group quiz gets its row when its
-- message is posted (`running`) and leaves that state exactly once: `finished`
-- with results, or `cancelled` without. After a restart every row that is
-- still `running` belongs to a quiz that is gone, so the boot sweep cancels it
-- and says so on its message. A solo quiz is written once, when it is done.
-- `question_ids` is what was asked: it keeps the next quiz from repeating them.
--
-- `quiz_results` holds one row per player per finished quiz.
--
-- `quiz_scores` is the running total per member and topic; the leaderboard and
-- the personal page read it.
--
-- No answers are stored, only counts. The write boundary is
-- services/quiz_service.py; CRUD primitives live in utils/db/quiz.py; per-guild
-- teardown is wired in guild_lifecycle.py::_teardown_quiz. Rollback by dropping
-- the three tables (no readers exist outside those modules).

CREATE TABLE IF NOT EXISTS quiz_matches (
    id            BIGSERIAL   PRIMARY KEY,
    guild_id      BIGINT      NOT NULL,
    channel_id    BIGINT,
    message_id    BIGINT,
    host_id       BIGINT      NOT NULL,
    mode          TEXT        NOT NULL,
    topic         TEXT        NOT NULL,
    question_ids  TEXT[]      NOT NULL DEFAULT '{}',
    status        TEXT        NOT NULL DEFAULT 'running',
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ended_at      TIMESTAMPTZ,
    CONSTRAINT quiz_matches_status_check
        CHECK (status IN ('running', 'finished', 'cancelled'))
);

CREATE INDEX IF NOT EXISTS idx_quiz_matches_running
    ON quiz_matches (guild_id)
    WHERE status = 'running';

CREATE TABLE IF NOT EXISTS quiz_results (
    match_id     BIGINT   NOT NULL REFERENCES quiz_matches (id) ON DELETE CASCADE,
    guild_id     BIGINT   NOT NULL,
    user_id      BIGINT   NOT NULL,
    place        SMALLINT NOT NULL,
    players      SMALLINT NOT NULL,
    won          BOOLEAN  NOT NULL,
    points       INTEGER  NOT NULL,
    asked        INTEGER  NOT NULL,
    correct      INTEGER  NOT NULL,
    best_streak  INTEGER  NOT NULL,
    PRIMARY KEY (match_id, user_id)
);

CREATE INDEX IF NOT EXISTS idx_quiz_results_member
    ON quiz_results (guild_id, user_id, match_id DESC);

CREATE TABLE IF NOT EXISTS quiz_scores (
    guild_id  BIGINT  NOT NULL,
    user_id   BIGINT  NOT NULL,
    topic     TEXT    NOT NULL,
    asked     INTEGER NOT NULL DEFAULT 0,
    correct   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id, topic)
);

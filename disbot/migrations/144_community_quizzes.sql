-- Migration 144: quizzes that members of one server wrote (`community_quizzes`).
--
-- A quiz is played only while `status` is 'approved'. Every edit raises
-- `revision` and sets the status back to 'draft', and staff decide about the
-- revision they read, so an approval never covers text nobody saw.
--
-- No scores or results are stored for these quizzes. The write boundary is
-- services/community_quiz_service.py; CRUD primitives live in
-- utils/db/community_quizzes.py. A quiz goes when its author leaves the server
-- (cogs/quiz_cog.py) and when the bot leaves (guild_lifecycle.py::_teardown_quiz).
-- Rollback: deploy the older code first, then drop both tables.

CREATE TABLE IF NOT EXISTS community_quizzes (
    id          BIGSERIAL   PRIMARY KEY,
    guild_id    BIGINT      NOT NULL,
    author_id   BIGINT      NOT NULL,
    title       TEXT        NOT NULL,
    status      TEXT        NOT NULL DEFAULT 'draft',
    revision    INTEGER     NOT NULL DEFAULT 1,
    decided_by  BIGINT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT community_quizzes_status_check
        CHECK (status IN ('draft', 'waiting', 'approved', 'refused'))
);

CREATE INDEX IF NOT EXISTS idx_community_quizzes_guild
    ON community_quizzes (guild_id);

CREATE TABLE IF NOT EXISTS community_quiz_questions (
    id       BIGSERIAL PRIMARY KEY,
    quiz_id  BIGINT    NOT NULL REFERENCES community_quizzes (id) ON DELETE CASCADE,
    prompt   TEXT      NOT NULL,
    answer   TEXT      NOT NULL,
    wrong    TEXT[]    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_community_quiz_questions_quiz
    ON community_quiz_questions (quiz_id);

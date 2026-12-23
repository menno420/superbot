-- Migration 115: quizzes that start later, once or again and again (`quiz_plans`).
--
-- `next_at` is when the invitation is posted. A plan with `every_seconds` moves
-- on to its next moment when it is claimed; a plan without is deleted. The claim
-- compares `next_at`, so one moment can never start two quizzes, and a restart
-- loses nothing but the quiz that was being played.
--
-- `problem` is why the last quiz of a repeating plan did not start (staff see
-- it on the admin page); empty when all is well.
--
-- The write boundary is services/quiz_plan_service.py; CRUD primitives live in
-- utils/db/quiz.py; per-guild teardown is wired in
-- guild_lifecycle.py::_teardown_quiz. Rollback by dropping the table.

CREATE TABLE IF NOT EXISTS quiz_plans (
    id             BIGSERIAL   PRIMARY KEY,
    guild_id       BIGINT      NOT NULL,
    channel_id     BIGINT      NOT NULL,
    created_by     BIGINT      NOT NULL,
    topic          TEXT        NOT NULL,
    mode           TEXT        NOT NULL,
    length         INTEGER     NOT NULL,
    difficulty     SMALLINT,
    join_seconds   INTEGER     NOT NULL,
    next_at        TIMESTAMPTZ NOT NULL,
    every_seconds  INTEGER,
    problem        TEXT        NOT NULL DEFAULT '',
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT quiz_plans_every_check
        CHECK (every_seconds IS NULL OR every_seconds > 0)
);

CREATE INDEX IF NOT EXISTS idx_quiz_plans_next_at ON quiz_plans (next_at);
CREATE INDEX IF NOT EXISTS idx_quiz_plans_guild ON quiz_plans (guild_id);

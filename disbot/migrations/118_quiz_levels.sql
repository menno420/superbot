-- Migration 118: quiz levels (Easy, Normal, Hard).
--
-- A right answer is worth 1, 2 or 3 points by level, and the leaderboard counts
-- points. Everything answered before counts as Normal, so 2 points each: in
-- `quiz_scores` and in the scorebook (116), which the weekly boards read.
--
-- `quiz_levels` is the level a member chose last; their next quiz starts there.
--
-- `quiz_plans.difficulty` stays and now holds the level: 1 Easy, 3 Hard, and
-- NULL or 2 Normal, which is what those plans asked for already.
--
-- Written only through services/quiz_service.py. Rollback: deploy the older code
-- first, then drop the table and the column and halve the scorebook's quiz rows.

ALTER TABLE quiz_scores ADD COLUMN IF NOT EXISTS points INTEGER NOT NULL DEFAULT 0;
UPDATE quiz_scores SET points = correct * 2;
UPDATE score_totals SET amount = amount * 2 WHERE stat = 'quiz';
UPDATE score_days SET amount = amount * 2 WHERE stat = 'quiz';

CREATE TABLE IF NOT EXISTS quiz_levels (
    guild_id  BIGINT   NOT NULL,
    user_id   BIGINT   NOT NULL,
    level     SMALLINT NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);

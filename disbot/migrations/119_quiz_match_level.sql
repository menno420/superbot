-- Migration 119: the level of every quiz (`quiz_matches.level`).
--
-- The records of the endless run are kept per level: ten right on Hard is more
-- than ten on Easy. NULL for quizzes from before levels; those have no record.
-- Written only through services/quiz_service.py. Rollback: deploy the older
-- code first, then drop the column.

ALTER TABLE quiz_matches ADD COLUMN IF NOT EXISTS level SMALLINT;

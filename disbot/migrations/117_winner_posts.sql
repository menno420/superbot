-- Migration 117: which week's winners were already posted, per server.
--
-- The bot takes a week by inserting its row and only then posts, so two running
-- copies (a deploy) or a restart can never post the same week twice. ``week`` is
-- the Monday the week started on.
--
-- Written only through services/weekly_winners_service.py; CRUD primitives live
-- in utils/db/scores.py, per-guild teardown goes with the scores. Rollback: drop
-- the table (deploy the code that stops using it first).

CREATE TABLE IF NOT EXISTS winner_posts (
    guild_id   BIGINT      NOT NULL,
    week       DATE        NOT NULL,
    posted_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, week)
);

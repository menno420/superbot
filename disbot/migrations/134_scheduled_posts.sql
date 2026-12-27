-- Migration 134: posts on a schedule.
--
-- Extends automation_rules / automation_runs (032, 033) so that a planned post is
-- claimed once, sent at most once, and can be reported as missed or unknown.
--
-- 'btd6_event' and 'post_btd6_event' are only named here: a new kind needs a
-- migration. Nothing installs or runs them yet.
--
-- Rollback: deploy older code first. The old CHECKs only fit again after deleting
-- the rows with the new kinds and statuses.
--
-- Forward-only and idempotent.

ALTER TABLE automation_rules DROP CONSTRAINT IF EXISTS automation_rules_trigger_kind_check;
ALTER TABLE automation_rules ADD CONSTRAINT automation_rules_trigger_kind_check CHECK (
    trigger_kind IN (
        'scheduled_time',
        'interval',
        'member_join',
        'setup_readiness_below',
        'binding_missing',
        'channel_inactive',
        'manual',
        'btd6_event'
    )
);

ALTER TABLE automation_rules DROP CONSTRAINT IF EXISTS automation_rules_action_kind_check;
ALTER TABLE automation_rules ADD CONSTRAINT automation_rules_action_kind_check CHECK (
    action_kind IN (
        'send_message',
        'assign_role',
        'remove_role',
        'post_readiness_summary',
        'post_leaderboard_summary',
        'bind_channel',
        'create_channel',
        'notify_owner',
        'post_btd6_event'
    )
);

-- Why the bot itself stopped a rule ('channel_gone', 'not_allowed', 'failed',
-- 'broken', 'time_passed'). NULL when it runs, or when a person switched it off.
ALTER TABLE automation_rules ADD COLUMN IF NOT EXISTS paused_reason TEXT;

ALTER TABLE automation_runs DROP CONSTRAINT IF EXISTS automation_runs_status_check;
ALTER TABLE automation_runs ADD CONSTRAINT automation_runs_status_check CHECK (
    status IN (
        'queued',
        'running',
        'success',
        'failure',
        'skipped',
        'missed',
        'unknown'
    )
);

-- The planned moment, the moment sending began, and the message that came of it.
ALTER TABLE automation_runs ADD COLUMN IF NOT EXISTS scheduled_for TIMESTAMPTZ;
ALTER TABLE automation_runs ADD COLUMN IF NOT EXISTS sending_at    TIMESTAMPTZ;
ALTER TABLE automation_runs ADD COLUMN IF NOT EXISTS message_id    BIGINT;

CREATE INDEX IF NOT EXISTS automation_runs_open_idx
    ON automation_runs (status, scheduled_for)
    WHERE status IN ('queued', 'running');

-- Migration 099's zero-based cursor stays readable by older workers.
-- No configuration, permissions, member identifiers or Discord content.
-- Rollback after reverting code: ALTER TABLE setup_session DROP COLUMN essential_progress;
ALTER TABLE setup_session ADD COLUMN IF NOT EXISTS essential_progress JSONB;

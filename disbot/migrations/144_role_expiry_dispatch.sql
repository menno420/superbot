-- A non-null timestamp means Discord removal may already have happened.
-- Never use its age to authorize a retry. Existing timers start unmarked.
ALTER TABLE role_grants ADD COLUMN IF NOT EXISTS expiry_started_at TIMESTAMPTZ;

-- New rows only. Old 30s values have no reliable record of intent.
-- To revert the default, SET DEFAULT 30 in a subsequent migration.
ALTER TABLE ai_guild_policy ALTER COLUMN cooldown_seconds SET DEFAULT 15;

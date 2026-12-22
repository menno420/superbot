-- Migration 110: "everywhere, but only when mentioned" for the server's AI.
--
-- The server's own choice was all or nothing: `natural_language_enabled` made
-- the bot answer every message in every channel. "Only when mentioned" existed
-- per channel and per category (`mode = 'mention_only'`), not for the server.
--
-- FALSE keeps every existing server exactly as it is. The column only matters
-- while `natural_language_enabled` is on. Written only by
-- services/ai_policy_mutation.set_guild_mention_only. Rollback: drop the column
-- (deploy the code that stops reading it first).

ALTER TABLE ai_guild_policy
    ADD COLUMN IF NOT EXISTS mention_only BOOLEAN NOT NULL DEFAULT FALSE;

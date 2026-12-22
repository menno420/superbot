-- Migration 111: whether the server's AI may look at pictures.
--
-- On means pictures in a message the AI answers are sent to the AI provider, so
-- FALSE keeps every existing server exactly as it is until an admin chooses.
-- Written only by services/ai_policy_mutation.set_guild_see_images. Rollback:
-- drop the column (deploy the code that stops reading it first).

ALTER TABLE ai_guild_policy
    ADD COLUMN IF NOT EXISTS see_images BOOLEAN NOT NULL DEFAULT FALSE;

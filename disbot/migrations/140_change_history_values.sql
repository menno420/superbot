-- Migration 140: the values of change_history as plain JSON.
--
-- The connection writes a Python value to JSONB by itself (utils/db/codec.py). The first
-- version of utils/db/change_history.py did that too, so a saved 'warn' became the text
-- '"warn"'. The rows that migration 139 copied were right, and could not be read back.
-- This takes the extra layer off the rows the bot wrote; those have a source, copied ones
-- have none. Rollback: none needed.

UPDATE change_history
   SET before = CASE WHEN jsonb_typeof(before) = 'string'
                     THEN (before #>> '{}')::jsonb ELSE before END,
       after  = CASE WHEN jsonb_typeof(after) = 'string'
                     THEN (after #>> '{}')::jsonb ELSE after END
 WHERE source IS NOT NULL;

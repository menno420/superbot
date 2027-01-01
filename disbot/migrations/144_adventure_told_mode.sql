-- Migration 144: in which story mode the AI told a turn.
--
-- `adventure_turns.told_mode` goes with `told` (migration 128): a server that
-- chooses a stricter mode no longer shows words that were told in a looser one.
-- NULL with words in `told` means standard: they are from before there were modes.
--
-- Written by services/adventure_service.py (keep_told). Rollback: the older code
-- ignores the column; deploy it first, then drop the column.

ALTER TABLE adventure_turns ADD COLUMN IF NOT EXISTS told_mode TEXT;

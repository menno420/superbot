-- Migration 133: requirements and chances per giveaway.
--
-- `rules` holds what staff chose for this one giveaway: who can enter and who
-- gets extra tickets (services/giveaway_rules.py knows the fields). An empty
-- object means what every giveaway had before: everybody may enter (or the one
-- `required_role_id`), and all chances are equal. So giveaways that were
-- already running keep their own rules and finish unchanged.
--
-- A member's earlier entries and wins are read from the finished giveaways and
-- their entries, which were kept all along; the index makes that quick. There
-- is no second counter that could disagree. `won_at` is when this entry was
-- drawn: a reroll can be weeks after the end. It is empty for older wins, and
-- those count from the end of their giveaway.
--
-- Rollback: drop the columns and the index after deploying code without them.

ALTER TABLE giveaways
    ADD COLUMN IF NOT EXISTS rules JSONB NOT NULL DEFAULT '{}'::jsonb;

ALTER TABLE giveaway_entries
    ADD COLUMN IF NOT EXISTS won_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_giveaway_entries_user
    ON giveaway_entries (user_id);

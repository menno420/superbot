-- Migration 139: who changed what in a server, with what is needed to put it back.
--
-- One row per saved change: settings, the channel a feature posts in, features and
-- filters per place, blocked words, and where the AI answers. The two older audit
-- tables (029 settings, 022 bindings) keep their job; what they hold already is copied
-- here once, so the history does not start empty.
--
-- kind and target are those of audit.action_recorded. before and after are JSON: a
-- stored text, or an object with every choice of that save. undo_of is the row that
-- this change put back.
--
-- Written by services/change_history.py. Rollback: drop the table.

CREATE TABLE IF NOT EXISTS change_history (
    id         BIGSERIAL   PRIMARY KEY,
    guild_id   BIGINT      NOT NULL,
    at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    actor_id   BIGINT,
    source     TEXT        CHECK (source IN ('website', 'discord')),
    topic      TEXT        NOT NULL,
    subsystem  TEXT        NOT NULL,
    kind       TEXT        NOT NULL,
    target     TEXT        NOT NULL,
    before     JSONB       NOT NULL,
    after      JSONB       NOT NULL,
    undo_of    BIGINT      REFERENCES change_history (id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_change_history_guild ON change_history (guild_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_change_history_target
    ON change_history (guild_id, target, id DESC);
CREATE INDEX IF NOT EXISTS idx_change_history_undo ON change_history (undo_of)
    WHERE undo_of IS NOT NULL;

INSERT INTO change_history
    (guild_id, at, actor_id, topic, subsystem, kind, target, before, after)
SELECT guild_id, at, actor_id,
       CASE WHEN subsystem IN ('automod', 'image_moderation')
              OR (subsystem = 'cleanup' AND name LIKE 'words%') THEN 'filters'
            WHEN subsystem = 'ai' THEN 'ai'
            ELSE 'settings' END,
       subsystem, kind, target, before, after
  FROM (
    SELECT guild_id, at, actor_id, subsystem, name, 'set_value' AS kind,
           'setting:' || subsystem || '.' || name AS target,
           COALESCE(to_jsonb(prev_value_raw), 'null'::jsonb) AS before,
           to_jsonb(new_value_raw) AS after
      FROM settings_mutation_audit
     WHERE guild_id <> 0
       AND prev_value_raw IS DISTINCT FROM new_value_raw
       AND actor_type <> 'backfill'
    UNION ALL
    SELECT guild_id, at, actor_id, subsystem, binding_name,
           CASE WHEN new_target_id IS NULL THEN 'clear_binding' ELSE 'upsert_binding' END,
           'binding:' || subsystem || '.' || binding_name,
           COALESCE(to_jsonb(old_target_id::text), 'null'::jsonb),
           COALESCE(to_jsonb(new_target_id::text), 'null'::jsonb)
      FROM binding_audit_log
     WHERE old_target_id IS DISTINCT FROM new_target_id
       AND actor_type <> 'backfill'
  ) AS earlier
 WHERE NOT EXISTS (SELECT 1 FROM change_history)
 ORDER BY at;

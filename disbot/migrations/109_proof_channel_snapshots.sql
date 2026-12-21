-- Migration 109: the proof channel's permissions before a prize session
-- (`proof_channel_snapshots`).
--
-- Granting prize access (`+prize`, `timedprize`, the panel, a giveaway draw)
-- replaces the proof channel's permission overwrites so only the winners and
-- the bot can see it. Ending the session used to write a fixed "read-only"
-- set instead of what was there before: a channel synced to its category came
-- back unsynced, staff-role overwrites were gone, and a private channel became
-- readable by everyone (ChatGPT live test 2026-12-21, P1).
--
-- One row per open prize session: the overwrites the channel had when the
-- session started, and whether it was synced to its category. A second grant
-- during a session keeps the first row (ON CONFLICT DO NOTHING), so the state
-- restored is always the one from before the first grant. The row is deleted
-- once the permissions are back; it survives restarts, so a timed session that
-- ends after one restores correctly.
--
-- `overwrites` is a JSON array of {"id", "type": "role"|"member", "allow",
-- "deny"} — ids and permission bits only.
--
-- The write boundary is services/proof_session.py; CRUD primitives live in
-- utils/db/proof_channel_snapshots.py; per-guild teardown is wired in
-- guild_lifecycle.py::_teardown_proof_channel_snapshots. Rollback by dropping
-- the table (no readers exist outside those modules).

CREATE TABLE IF NOT EXISTS proof_channel_snapshots (
    guild_id    BIGINT      NOT NULL,
    channel_id  BIGINT      NOT NULL,
    synced      BOOLEAN     NOT NULL,
    category_id BIGINT,
    overwrites  JSONB       NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, channel_id)
);

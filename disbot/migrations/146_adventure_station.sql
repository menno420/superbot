-- Private, server-local drafts and one recoverable Ticket Engine table per channel.
-- Additive. Roll back the worker first and keep these tables for recovery.
-- Only drop adventure_stations then adventure_rosters after approved data removal.
CREATE TABLE IF NOT EXISTS adventure_rosters (
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    version BIGINT NOT NULL,
    workshop TEXT NOT NULL,
    selected INTEGER,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS adventure_stations (
    id BIGSERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL UNIQUE,
    host BIGINT NOT NULL,
    character_id INTEGER NOT NULL,
    revision INTEGER NOT NULL,
    guest BIGINT,
    receipt TEXT,
    status TEXT NOT NULL CHECK (status IN ('lobby','active','paused','done')),
    generation BIGINT NOT NULL DEFAULT 1,
    attempts INTEGER NOT NULL DEFAULT 0,
    expires TIMESTAMPTZ NOT NULL,
    FOREIGN KEY (guild_id,host) REFERENCES adventure_rosters(guild_id,user_id) ON DELETE CASCADE,
    FOREIGN KEY (guild_id,guest) REFERENCES adventure_rosters(guild_id,user_id) ON DELETE CASCADE,
    CHECK (guest IS NULL OR guest <> host)
);
CREATE INDEX IF NOT EXISTS adventure_stations_guild ON adventure_stations (guild_id,expires);

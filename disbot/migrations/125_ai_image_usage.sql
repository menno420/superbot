-- Durable, prompt-free reservation ledger for the Cloudflare image pilot.
CREATE TABLE ai_image_usage (
    request_id BIGINT PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    profile TEXT NOT NULL CHECK (profile IN ('quick', 'quality')),
    usage_day DATE NOT NULL DEFAULT ((NOW() AT TIME ZONE 'UTC')::date),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    reserved_tenths INTEGER NOT NULL CHECK (reserved_tenths > 0),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'success', 'blocked', 'unavailable')),
    settled_at TIMESTAMPTZ
);
CREATE INDEX ai_image_usage_day_idx ON ai_image_usage (usage_day, user_id);
CREATE INDEX ai_image_usage_pending_idx ON ai_image_usage (created_at)
    WHERE status = 'pending';

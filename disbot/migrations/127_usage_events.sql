-- Deployment-local telemetry. No member IDs, payloads, or second image ledger.
CREATE TABLE IF NOT EXISTS usage_events (
    event_id UUID PRIMARY KEY,
    root UUID NOT NULL,
    occurred TIMESTAMPTZ NOT NULL,
    guild BIGINT,
    actor TEXT NOT NULL CHECK (actor IN ('member','system','unknown')),
    kind TEXT NOT NULL CHECK (kind IN
        ('command','interaction','job','task','provider','budget','delivery','sample','stage')),
    feature VARCHAR(80) NOT NULL,
    outcome TEXT NOT NULL CHECK (outcome IN
        ('ok','denied','blocked','error','timeout','limited','unavailable','duplicate','cancelled','degraded','cached')),
    duration_ms BIGINT,
    provider VARCHAR(32) NOT NULL,
    model VARCHAR(96) NOT NULL,
    fresh BIGINT,
    cached BIGINT,
    written BIGINT,
    output BIGINT,
    input_total BIGINT,
    neuron_tenths BIGINT,
    rss_bytes BIGINT,
    pool_busy BIGINT,
    count BIGINT NOT NULL CHECK (count > 0),
    version SMALLINT NOT NULL,
    account_scope TEXT NOT NULL DEFAULT 'worker',
    -- No price or invoice source at launch. Never turn missing cost into zero.
    cost_basis TEXT NOT NULL DEFAULT 'unknown'
        CHECK (cost_basis IN ('unknown','estimate','invoice','included')),
    cost_micros BIGINT,
    currency CHAR(3),
    price_revision VARCHAR(64),
    CHECK ((cost_basis = 'unknown' AND cost_micros IS NULL AND currency IS NULL)
        OR (cost_basis <> 'unknown' AND cost_micros IS NOT NULL AND currency IS NOT NULL
            AND price_revision IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS usage_events_time ON usage_events (occurred);
CREATE INDEX IF NOT EXISTS usage_events_guild_time ON usage_events (guild, occurred);
CREATE INDEX IF NOT EXISTS usage_events_root ON usage_events (root);

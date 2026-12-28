-- One verified funding period per opaque ID. Money in micro-USD.
-- Retain indefinitely, independently of usage_events retention.
CREATE TABLE IF NOT EXISTS ai_funding (
    period_id UUID PRIMARY KEY,
    scope_id UUID NOT NULL,
    source TEXT NOT NULL CHECK (source IN
        ('openai_promo', 'openai_purchased', 'anthropic', 'cloudflare_image',
         'cloudflare_video', 'search')),
    starts TIMESTAMPTZ NOT NULL,
    expires TIMESTAMPTZ NOT NULL,
    observed TIMESTAMPTZ NOT NULL,
    fresh_until TIMESTAMPTZ NOT NULL,
    amount BIGINT NOT NULL CHECK (amount > 0),
    remaining BIGINT NOT NULL CHECK (remaining BETWEEN 0 AND amount),
    external_hold BIGINT NOT NULL CHECK (external_hold >= 0),
    -- Operator-approved maxima per identity for the entire period. No defaults.
    price_version TEXT NOT NULL CHECK (btrim(price_version) <> ''),
    request_cap BIGINT NOT NULL CHECK (request_cap > 0),
    actor_cap BIGINT NOT NULL CHECK (actor_cap > 0),
    guild_cap BIGINT NOT NULL CHECK (guild_cap > 0),
    paused BOOLEAN NOT NULL DEFAULT FALSE,
    CHECK (starts <= observed AND observed < fresh_until AND fresh_until <= expires),
    UNIQUE (scope_id, starts)
);

CREATE TABLE IF NOT EXISTS ai_attempts (
    attempt_id UUID PRIMARY KEY,
    task_id UUID NOT NULL,
    -- Period-specific pseudonyms. Neither Discord IDs nor prompt content.
    actor_key UUID NOT NULL,
    guild_key UUID NOT NULL,
    period_id UUID NOT NULL REFERENCES ai_funding(period_id),
    price_version TEXT NOT NULL CHECK (price_version <> ''),
    bound BIGINT NOT NULL CHECK (bound > 0),
    actual BIGINT CHECK (actual >= 0),
    state TEXT NOT NULL CHECK (state IN
        ('held','submitted','uncertain','settled','released')),
    reflected BOOLEAN NOT NULL DEFAULT FALSE,
    created TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    settled_at TIMESTAMPTZ,
    CHECK ((state = 'settled') = (actual IS NOT NULL)),
    CHECK ((state = 'settled') = (settled_at IS NOT NULL)),
    CHECK (NOT reflected OR state = 'settled')
);
CREATE INDEX IF NOT EXISTS ai_attempts_period ON ai_attempts(period_id);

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
    paused BOOLEAN NOT NULL DEFAULT FALSE,
    CHECK (starts <= observed AND observed < fresh_until AND fresh_until <= expires),
    UNIQUE (scope_id, starts)
);

CREATE TABLE IF NOT EXISTS ai_attempts (
    attempt_id UUID PRIMARY KEY,
    task_id UUID NOT NULL,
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

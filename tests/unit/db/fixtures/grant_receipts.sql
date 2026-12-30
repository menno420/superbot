-- Disposable Q-0293 prototype only. No startup migration or timer backfill.
-- Creating the target is an explicit enrollment by a trusted caller.
CREATE TABLE grant_member (
    guild_id bigint NOT NULL CHECK (guild_id > 0),
    member_id bigint NOT NULL CHECK (member_id > 0),
    joined_at timestamptz NOT NULL CHECK (isfinite(joined_at)),
    -- Mint a fresh token even for re-enrollment without leaving Discord.
    enrollment uuid NOT NULL UNIQUE,
    -- Independent witness for loss of both a manifest and all its receipts.
    request_count bigint NOT NULL DEFAULT 0 CHECK (request_count >= 0),
    PRIMARY KEY (guild_id, member_id, joined_at),
    UNIQUE (guild_id, member_id)
);

-- Preserve the whole manifest even if a role disappears during delivery.
CREATE TABLE grant_request (
    guild_id bigint NOT NULL,
    member_id bigint NOT NULL,
    joined_at timestamptz NOT NULL,
    request_id uuid NOT NULL,
    role_ids bigint[] NOT NULL CHECK (cardinality(role_ids) > 0),
    PRIMARY KEY (guild_id, member_id, joined_at, request_id),
    FOREIGN KEY (guild_id, member_id, joined_at) REFERENCES grant_member ON DELETE CASCADE
);

CREATE TABLE grant_target (
    target_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    guild_id bigint NOT NULL CHECK (guild_id > 0),
    member_id bigint NOT NULL CHECK (member_id > 0),
    joined_at timestamptz NOT NULL CHECK (isfinite(joined_at)),
    role_id bigint NOT NULL CHECK (role_id > 0),
    revision bigint NOT NULL DEFAULT 0 CHECK (revision >= 0),
    revoked boolean NOT NULL DEFAULT false,
    -- A deleted Discord ID retains its receipts until membership erasure.
    retired boolean NOT NULL DEFAULT false,
    FOREIGN KEY (guild_id, member_id, joined_at) REFERENCES grant_member ON DELETE CASCADE,
    UNIQUE (guild_id, member_id, role_id)
);

-- Sources refer to stable keys (including message ID + emoji), never chat content.
CREATE TABLE grant_source (
    target_id bigint NOT NULL REFERENCES grant_target ON DELETE CASCADE,
    kind text NOT NULL CHECK (kind IN
        ('menu','reaction','timer','xp','tenure','staff','welcome','adventure','rule')),
    source_key text NOT NULL CHECK (source_key ~ '[^[:space:]]' AND length(source_key) <= 160),
    expires_at timestamptz CHECK (isfinite(expires_at)),
    CHECK ((kind = 'timer') = (expires_at IS NOT NULL)),
    PRIMARY KEY (target_id, kind, source_key)
);

-- One sub-operation per role. One member action may reserve several targets
-- in a single transaction using the same request ID, in role ID order.
CREATE TABLE grant_operation (
    target_id bigint NOT NULL REFERENCES grant_target ON DELETE CASCADE,
    request_id uuid NOT NULL,
    expected_revision bigint NOT NULL CHECK (expected_revision >= 0),
    action text NOT NULL CHECK (action IN ('add','expire','release','recalculate','revoke','restore')),
    kind text NOT NULL CHECK (kind IN
        ('menu','reaction','timer','xp','tenure','staff','welcome','adventure','rule')),
    source_key text NOT NULL CHECK (source_key ~ '[^[:space:]]' AND length(source_key) <= 160),
    deadline timestamptz CHECK (isfinite(deadline)),
    CHECK (action <> 'expire' OR kind = 'timer'),
    CHECK ((kind = 'timer' AND action IN ('add','expire')) = (deadline IS NOT NULL)),
    exclusive_exit boolean NOT NULL,
    discord_delta text NOT NULL CHECK (discord_delta IN ('keep','add','remove')),
    CHECK (action <> 'release' OR kind NOT IN ('xp','tenure')),
    CHECK (action <> 'recalculate' OR kind IN ('xp','tenure')),
    status text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','confirmed','aborted')),
    CHECK (action NOT IN ('revoke','restore') OR kind = 'staff'),
    PRIMARY KEY (target_id, request_id)
);

CREATE UNIQUE INDEX one_pending_operation
    ON grant_operation (target_id) WHERE status = 'pending';

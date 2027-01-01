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
    refused_count bigint NOT NULL DEFAULT 0 CHECK (refused_count >= 0),
    sealed_through bigint NOT NULL DEFAULT 0 CHECK (sealed_through BETWEEN 0 AND request_count),
    open_events uuid[] NOT NULL DEFAULT '{}',
    PRIMARY KEY (guild_id, member_id, joined_at),
    UNIQUE (guild_id, member_id)
);

-- Preserve the whole manifest even if a role disappears during delivery.
CREATE TABLE grant_request (
    guild_id bigint NOT NULL,
    member_id bigint NOT NULL,
    joined_at timestamptz NOT NULL,
    request_id uuid NOT NULL,
    role_ids bigint[] CHECK (cardinality(role_ids) BETWEEN 1 AND 25),
    -- No ordinal for a refused event. Keep only its immutable replay key.
    ordinal bigint CHECK (ordinal > 0),
    CHECK (ordinal IS NOT NULL OR role_ids IS NULL),
    evidence jsonb DEFAULT '[]',
    CHECK ((role_ids IS NULL) = (evidence IS NULL)),
    UNIQUE (guild_id, member_id, joined_at, ordinal),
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
    -- Keep through restoration and receipt sealing. Never revive earlier earnings.
    last_revoke bigint NOT NULL DEFAULT 0 CHECK (last_revoke >= 0),
    -- Separate from live sources, which are empty after a revocation.
    state_witness jsonb NOT NULL,
    source_witness jsonb NOT NULL DEFAULT '[]',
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
    -- One independent producer witness per coordinated instruction.
    producer jsonb,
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


-- Sealing removes receipt payloads but never releases the original event key.
-- Trusted erasure deletes the membership first and cascades in this transaction.
CREATE FUNCTION protect_grant_event() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='DELETE' THEN
        IF OLD.role_ids IS NULL AND EXISTS (
            SELECT FROM grant_member WHERE guild_id=OLD.guild_id
            AND member_id=OLD.member_id AND joined_at=OLD.joined_at
        ) THEN
            RAISE EXCEPTION 'sealed event' USING ERRCODE='23514';
        END IF;
        RETURN OLD;
    END IF;
    IF OLD.role_ids IS NULL OR
       (OLD.guild_id, OLD.member_id, OLD.joined_at, OLD.request_id, OLD.ordinal)
       IS DISTINCT FROM
       (NEW.guild_id, NEW.member_id, NEW.joined_at, NEW.request_id, NEW.ordinal) THEN
        RAISE EXCEPTION 'immutable event identity' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER immutable_grant_event BEFORE UPDATE OR DELETE ON grant_request
    FOR EACH ROW EXECUTE FUNCTION protect_grant_event();

CREATE INDEX grant_open_events ON grant_request (guild_id, member_id, joined_at, ordinal)
    WHERE role_ids IS NOT NULL;

-- Only the open window has operations. Encode instants independent of session timezone.
CREATE VIEW grant_evidence AS
    SELECT guild_id, member_id, joined_at, request_id,
           array_agg(role_id ORDER BY role_id) AS recorded,
           jsonb_agg(jsonb_build_array(
               target_id, role_id, expected_revision, action, kind, source_key,
               deadline AT TIME ZONE 'UTC', exclusive_exit, discord_delta, status, producer
           ) ORDER BY role_id) AS snapshot,
           bool_or(status='confirmed') AND bool_or(status='aborted') AS mixed,
           bool_or(retired AND status='pending') AS uncertain
    FROM grant_operation JOIN grant_target USING(target_id)
    GROUP BY guild_id, member_id, joined_at, request_id;

-- Never retarget live sources after sealing or rebind a membership in place.
CREATE FUNCTION reject_grant_rebinding() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'immutable grant identity' USING ERRCODE='23514';
END $$;

CREATE TRIGGER immutable_grant_target
    BEFORE UPDATE OF target_id, guild_id, member_id, joined_at, role_id ON grant_target
    FOR EACH ROW EXECUTE FUNCTION reject_grant_rebinding();

CREATE TRIGGER immutable_grant_member
    BEFORE UPDATE OF guild_id, member_id, joined_at, enrollment ON grant_member
    FOR EACH ROW EXECUTE FUNCTION reject_grant_rebinding();

CREATE TRIGGER immutable_grant_source
    BEFORE UPDATE OF target_id, kind, source_key ON grant_source
    FOR EACH ROW EXECUTE FUNCTION reject_grant_rebinding();


-- A surviving menu must not conceal loss of an independent earned grant.
CREATE VIEW grant_live_sources AS
    SELECT target_id, jsonb_agg(jsonb_build_array(
        kind, source_key, expires_at AT TIME ZONE 'UTC'
    ) ORDER BY kind,source_key) AS snapshot
    FROM grant_source GROUP BY target_id;

-- Cursor fence. Reservation and sealing already advance the two watermarks.
-- Finishing, retiring and creating targets must invalidate private pages too.
ALTER TABLE grant_member ADD COLUMN projection_revision bigint NOT NULL DEFAULT 0;
CREATE FUNCTION advance_grant_projection() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE subject grant_target%ROWTYPE;
BEGIN
    IF TG_OP='INSERT' THEN
        NEW.state_witness := jsonb_build_array(NEW.role_id, NEW.revision, NEW.revoked, NEW.retired, NEW.last_revoke);
    END IF;
    IF TG_OP='DELETE' THEN subject := OLD; ELSE subject := NEW; END IF;
    PERFORM 1 FROM grant_member WHERE guild_id=subject.guild_id AND member_id=subject.member_id
        AND joined_at=subject.joined_at FOR UPDATE NOWAIT;
    IF FOUND THEN
        -- A sealed receipt no longer names its target. Preserve the target
        -- and its moderation fence until the parent membership is erased.
        IF TG_OP='DELETE' AND EXISTS (
            SELECT FROM grant_member WHERE guild_id=subject.guild_id
              AND member_id=subject.member_id AND joined_at=subject.joined_at
              AND sealed_through>0
        ) THEN
            RAISE EXCEPTION 'retire sealed targets in place' USING ERRCODE='23514';
        END IF;
        UPDATE grant_member SET projection_revision=projection_revision+1
        WHERE guild_id=subject.guild_id AND member_id=subject.member_id AND joined_at=subject.joined_at;
    END IF;
    IF TG_OP='DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER grant_projection_changed BEFORE INSERT OR UPDATE OR DELETE ON grant_target
    FOR EACH ROW EXECUTE FUNCTION advance_grant_projection();

-- Keep even an ineligible first crossing until enrollment erasure. A later
-- correction or role edit must not manufacture a new first crossing.
CREATE TABLE grant_earned_crossing (
    event uuid PRIMARY KEY,
    enrollment uuid NOT NULL REFERENCES grant_member(enrollment) ON DELETE CASCADE,
    target_id bigint NOT NULL REFERENCES grant_target(target_id)
        DEFERRABLE INITIALLY DEFERRED,
    revision bigint NOT NULL CHECK (revision >= 0),
    kind text NOT NULL CHECK (kind IN ('xp','tenure')),
    chain_id bigint NOT NULL CHECK (chain_id > 0),
    threshold_id bigint NOT NULL CHECK (threshold_id > 0),
    threshold bigint NOT NULL,
    previous_value bigint NOT NULL,
    current_value bigint NOT NULL,
    config_revision bigint NOT NULL CHECK (config_revision > 0),
    actor_id bigint NOT NULL CHECK (actor_id > 0),
    eligible boolean NOT NULL,
    -- Capture while quarantined is evidence for review only, never dispatch.
    review_only boolean NOT NULL DEFAULT false,
    captured_in xid8 NOT NULL DEFAULT pg_current_xact_id(),
    CHECK (0 <= previous_value AND previous_value < threshold AND threshold <= current_value),
    UNIQUE (enrollment, kind, chain_id, threshold_id)
);

CREATE FUNCTION protect_grant_evidence() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='UPDATE' OR EXISTS (
        SELECT FROM grant_member WHERE enrollment=OLD.enrollment
    ) THEN
        RAISE EXCEPTION 'immutable grant evidence' USING ERRCODE='23514';
    END IF;
    RETURN OLD;
END $$;
CREATE TRIGGER immutable_earned_crossing BEFORE UPDATE OR DELETE ON grant_earned_crossing
    FOR EACH ROW EXECUTE FUNCTION protect_grant_evidence();


-- Reject cross-member links even from malformed fixture writers. A new
-- crossing invalidates any queued private page, including a refused tier.
CREATE FUNCTION check_grant_evidence_scope() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    UPDATE grant_member m SET projection_revision=m.projection_revision+1
    FROM grant_target t
    WHERE t.target_id=NEW.target_id AND m.enrollment=NEW.enrollment
      AND (t.guild_id,t.member_id,t.joined_at)=(m.guild_id,m.member_id,m.joined_at);
    IF NOT FOUND THEN
        RAISE EXCEPTION 'grant evidence enrollment mismatch' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER earned_projection_changed AFTER INSERT ON grant_earned_crossing
    FOR EACH ROW EXECUTE FUNCTION check_grant_evidence_scope();

CREATE INDEX grant_earned_unsubmitted ON grant_earned_crossing (enrollment,event)
    WHERE eligible;
CREATE INDEX grant_earned_target ON grant_earned_crossing (target_id,event);

-- A committed earning remains a reason to protect access even when its
-- request was refused or another source changed the target revision.
-- This view grants no authority to adopt, add or recreate a source.
CREATE VIEW grant_unrepresented_earnings AS
    SELECT c.event,c.enrollment,c.target_id,t.role_id,c.kind,c.threshold,
           c.revision,c.review_only,c.captured_in
    FROM grant_earned_crossing c JOIN grant_target t USING(target_id)
    WHERE c.eligible AND NOT t.retired AND NOT t.revoked
      AND c.revision >= t.last_revoke
      AND NOT EXISTS (
          SELECT FROM grant_source s WHERE s.target_id=c.target_id AND s.kind=c.kind
            AND s.source_key=c.chain_id::text || ':' || c.threshold_id::text
      );

-- No production DDL. Only a trusted approver may insert these short-lived
-- capabilities. No UPDATE authority. Spending or cancellation deletes the row.
CREATE TABLE grant_enrollment_approval (
    guild_id bigint NOT NULL CHECK (guild_id > 0),
    member_id bigint NOT NULL CHECK (member_id > 0),
    joined_at timestamptz NOT NULL CHECK (isfinite(joined_at)),
    actor_id bigint NOT NULL CHECK (actor_id > 0),
    ticket uuid NOT NULL UNIQUE,
    role_ids bigint[] NOT NULL CHECK (
        array_ndims(role_ids) = 1 AND cardinality(role_ids) BETWEEN 1 AND 250
        AND array_position(role_ids, NULL) IS NULL AND 0 < ALL(role_ids)
    ),
    expires_at timestamptz NOT NULL DEFAULT (clock_timestamp() + interval '5 minutes')
        CHECK (isfinite(expires_at)),
    issued_in xid8 NOT NULL DEFAULT pg_current_xact_id(),
    PRIMARY KEY (guild_id, member_id)
);
CREATE TRIGGER immutable_enrollment_approval BEFORE UPDATE ON grant_enrollment_approval
    FOR EACH ROW EXECUTE FUNCTION reject_grant_rebinding();
CREATE INDEX grant_approval_expiry ON grant_enrollment_approval (expires_at, ticket);

-- Opaque upstream decision IDs only, no member linkage or ticket.
-- Retain until the original decision itself is too old to accept.
CREATE TABLE grant_approval_replay (
    decision uuid PRIMARY KEY,
    expires_at timestamptz NOT NULL CHECK (isfinite(expires_at))
);
CREATE TRIGGER immutable_approval_replay BEFORE UPDATE ON grant_approval_replay
    FOR EACH ROW EXECUTE FUNCTION reject_grant_rebinding();
CREATE INDEX grant_replay_expiry ON grant_approval_replay (expires_at, decision);

-- Never infer a grant, removal or completed revocation from an external
-- observation. Keep the whole membership paused, including pending batches.
CREATE TABLE grant_review_hold (
    enrollment uuid NOT NULL REFERENCES grant_member(enrollment) ON DELETE CASCADE,
    target_id bigint NOT NULL REFERENCES grant_target(target_id)
        DEFERRABLE INITIALLY DEFERRED,
    event uuid NOT NULL,
    reason text NOT NULL CHECK (reason IN ('staff_revoke','external_removal')),
    actor_id bigint CHECK (actor_id > 0),
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK ((reason='staff_revoke') = (actor_id IS NOT NULL)),
    PRIMARY KEY (enrollment,event)
);
CREATE INDEX grant_review_target ON grant_review_hold (target_id);
CREATE TRIGGER immutable_grant_review BEFORE UPDATE OR DELETE ON grant_review_hold
    FOR EACH ROW EXECUTE FUNCTION protect_grant_evidence();
CREATE TRIGGER grant_review_projection AFTER INSERT ON grant_review_hold
    FOR EACH ROW EXECUTE FUNCTION check_grant_evidence_scope();

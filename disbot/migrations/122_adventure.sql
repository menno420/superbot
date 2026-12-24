-- Migration 122: adventures (`adventures`, `adventure_players`, `adventure_turns`).
--
-- `adventures` holds one row per adventure. `state` is the whole game as JSON
-- (services/adventure/state.py), written in the same transaction as the turn
-- that changed it, so a restart costs nothing. `revision` goes up with every
-- change; `shown` is the revision that is on the Discord message. When they
-- differ the message is painted again: a lost message never means a second roll.
-- `deadline` is when the clock looks at it: the end of a lobby, of a turn, or of
-- a pause.
--
-- `adventure_players` is who takes part, as which hero.
--
-- `adventure_turns` is what happened: one row per turn, never two. It is the
-- journal, and what an AI storyteller will read. No chat messages are stored.
--
-- The write boundary is services/adventure_service.py; CRUD primitives live in
-- utils/db/adventure.py; per-guild teardown is wired in
-- guild_lifecycle.py::_teardown_adventures. Rollback: deploy the older code
-- first, then drop the three tables.

CREATE TABLE IF NOT EXISTS adventures (
    id            BIGSERIAL   PRIMARY KEY,
    guild_id      BIGINT      NOT NULL,
    channel_id    BIGINT      NOT NULL,
    thread_id     BIGINT,
    lobby_id      BIGINT,
    message_id    BIGINT,
    host_id       BIGINT      NOT NULL,
    story         TEXT        NOT NULL,
    level         SMALLINT    NOT NULL,
    pace          TEXT        NOT NULL,
    status        TEXT        NOT NULL DEFAULT 'lobby',
    state         JSONB,
    revision      INTEGER     NOT NULL DEFAULT 1,
    shown         INTEGER     NOT NULL DEFAULT 0,
    shown_scene   TEXT,
    ending        TEXT,
    note          TEXT        NOT NULL DEFAULT '',
    deadline      TIMESTAMPTZ,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT adventures_status_check
        CHECK (status IN ('lobby', 'active', 'paused', 'finished', 'cancelled'))
);

CREATE INDEX IF NOT EXISTS idx_adventures_open
    ON adventures (deadline)
    WHERE status IN ('lobby', 'active', 'paused');

CREATE INDEX IF NOT EXISTS idx_adventures_guild
    ON adventures (guild_id);

CREATE TABLE IF NOT EXISTS adventure_players (
    adventure_id  BIGINT      NOT NULL REFERENCES adventures (id) ON DELETE CASCADE,
    user_id       BIGINT      NOT NULL,
    hero          TEXT        NOT NULL,
    is_gone       BOOLEAN     NOT NULL DEFAULT FALSE,
    joined_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (adventure_id, user_id)
);

CREATE INDEX IF NOT EXISTS idx_adventure_players_member
    ON adventure_players (user_id);

CREATE TABLE IF NOT EXISTS adventure_turns (
    adventure_id  BIGINT      NOT NULL REFERENCES adventures (id) ON DELETE CASCADE,
    turn          INTEGER     NOT NULL,
    scene         TEXT        NOT NULL,
    choices       JSONB       NOT NULL,
    events        JSONB       NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (adventure_id, turn)
);

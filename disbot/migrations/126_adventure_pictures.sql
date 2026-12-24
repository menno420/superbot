-- Migration 126: one picture for each scene of an adventure story.
--
-- Made once by the image gateway and then shown to every group, so a scene costs
-- one image and not one for each game. `fingerprint` is of the words the picture
-- was made from: a changed scene gets a new picture. No server or member is in it.
--
-- Written by services/adventure/illustrations.py; CRUD in
-- utils/db/adventure_pictures.py. Rollback: deploy the older code, drop the table.

CREATE TABLE IF NOT EXISTS adventure_pictures (
    story        TEXT        NOT NULL,
    scene        TEXT        NOT NULL,
    fingerprint  TEXT        NOT NULL,
    mime         TEXT        NOT NULL CHECK (mime IN ('image/jpeg', 'image/png')),
    model        TEXT        NOT NULL,
    image        BYTEA       NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (story, scene)
);

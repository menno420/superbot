# 2026-12-21 — cog-routing lookups work with real channel IDs

> **Status:** `in-progress`
> **Run type:** owner-directed review → bugfix

- **📊 Model:** opus-5 · high · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXUsnP57SPGnBFRq29v](https://claude.ai/code/session_01QRypXUsnP57SPGnBFRq29v) · "SuperBot review, swear jar, uwulock v2"

## Order

Owner, live: *"review the current state of the bot"*. This PR fixes the one real error class the
review found in the production logs.

## Found

Deploy `cdb9b252` (sb #2493) logged 78 × `access_projection: routing axis raised: invalid input
for query argument $3: 1403818013408624642 (value out of int32 range)` between 12:15Z and 12:29Z.

1. `utils/db/command_routing.get_one` compared `COALESCE(scope_id, -1) = COALESCE($3, -1)`.
   PostgreSQL infers `$3` from the `-1` literal as `integer`, so every channel- or category-scope
   lookup with a real snowflake raised. `access_projection` caught it and reported "unknown"; a
   per-channel cog toggle saved by the setup wizard was never read back.
2. `services/setup_operations._preflight_set_cog_routing` called the keyword-only
   `is_cog_enabled(guild_id, op.subsystem, channel_id=…)` positionally: a `TypeError` on every
   call, hidden by the fail-safe `except`. Its test used a plain `AsyncMock`, which accepts any
   call shape.

## Done

- `COALESCE($3::bigint, -1)`; the docstring says why the cast is load-bearing.
- The preflight calls the resolver by keyword (`category_id=None`).

## Verification

- `tests/unit/services/test_command_routing_snowflake.py`, 3 tests: the SQL cast pin, the
  preflight under `autospec`, and a real-Postgres round trip with the production snowflake (skips
  without `DATABASE_URL`, like the wager integration test). All three fail on `86b44aa` and pass
  after the fix (run against local Postgres 16).

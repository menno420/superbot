# 2026-12-21 — cog-routing lookups work with real channel IDs

> **Status:** `complete`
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
- `python3.10 scripts/check_quality.py --full`: exit 0 (14352 passed, 11 skipped, 2 xfailed).
  `python3.10 scripts/check_architecture.py --mode strict`: exit 0.

## Review

No Codex round: a two-line fix with red-then-green regression tests. The owner said earlier today
not to request rounds that are not super important.

## Also seen in the review (not changed here)

- Deploy `cdb9b252` logged `config_arbitration: binding kind drift` for one guild:
  `governance.moderator_role` and `trusted_role` are stored as *channel* bindings. That is data in
  that server, surfaced to the owner; it is not a code change.
- `Unhandled interaction prefix` warnings follow each restart: clicks on panels opened before the
  restart. Expected residue (`REASONED`).
- BTD6 ingestion `unexpected_fetch_error` back-offs: the upstream NK API, retried by design.

## Close

Flipped `complete` after the full gate; the claim file is deleted in the same push.

## 💡 Session idea

**Idea:** a check that finds `COALESCE($N, <int literal>)` against a BIGINT column in
`disbot/utils/db/` and asks for an explicit cast.
**Why:** this bug class only surfaces with real 18-digit snowflakes, never with the small IDs the
unit tests use. Small, recorded here only.

## ⟲ Previous-session review

The uwulock session (sb #2494) read every deploy before the next merge. That is why this review
could pin the int32 warnings to `cdb9b252` with confidence. What it missed: those 78 warnings were
already in that same deploy's log when it read it healthy. Its check looked for tracebacks and
`ERROR` and skipped `warn`. **Improvement:** the deploy read should also group the `warn` lines
(the grouping script used here) and name any new warning class, not only count errors.

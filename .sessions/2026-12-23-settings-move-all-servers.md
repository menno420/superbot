# 2026-12-23 — move old settings in all servers at once

> **Status:** `complete`
> **Run type:** owner-directed fix

- **📊 Model:** claude · opus-5.6 · high · fix
- **📍 Venue:** owner laptop (Windows)

## Done

- The start-up warning "Config arbitration" is a real one: live `!platform consistency` showed
  `fallback=5; missing=1`, for `economy.log_channel` in servers that were never moved to the new
  storage place. Harmless, because the old place is still read.
- `!platform backfill all` (preview) and `!platform backfill apply all` do the move for every server.
  Bot owner only; the names of servers go to a DM.
- A server that never chose a channel no longer causes the warning; a deleted channel does.
- `!btd6 ops seed-data` was run with the owner's yes: six changed files, game version 58.1.
- The giveaway fix (`disbot/utils/discord_retry.py`) was tried live: count, draw and one announcement.

- The button router wrote a false warning, and kept a metric label, for every random button name.
  Now only a named button that nothing listens to is logged, and random names share one label.
- A failed Bloons import names the kind of error; a timeout used to log an empty text.

- The live move did nothing the first time: `upsert_checkpoint` used a bare `completed_at` in
  `ON CONFLICT DO UPDATE`, which Postgres refuses as ambiguous. The mocked tests could not see it, so
  the move had never worked. Fixed, with tests on a real Postgres and one that CI runs too.

## Open

- After the deploy: run `!platform backfill apply all` (the owner said yes to the five servers).

## Context delta

- **Discovered by hand:** `missing` in the arbitration counters includes servers that simply never
  chose a channel; `by_binding_status` tells the two apart.

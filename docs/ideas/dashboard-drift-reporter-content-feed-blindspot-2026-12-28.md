# Idea — teach `check_dashboard_data --drift` to see the content feeds, not just structural counts

> **Status:** `ideas` — capture only. **Not a plan, not approval.** Session idea (2026-12-28, Q-0089,
> from the Q-0107 reconciliation pass for issue #2764). Friction→guard / tooling. Disposable (Q-0105).
>
> **Subsystem:** none (dev tooling — `scripts/check_dashboard_data.py` + the dashboard/botsite feeds).

## The observation (lived this run, not hypothetical)

This pass ran `python3.11 scripts/check_dashboard_data.py --drift` first, as the routine directs.
It reported **`OK ✓ (0 warning(s); 64 cogs validated)`** — i.e. "the committed artifact is fresh."
Then the mandated `export_dashboard_data.py` regen **rewrote real content** in
`dashboard/data/dashboard.json` (and the `botsite/` feeds): ideas count `258 → 259`, a new idea
entry, `BUG-0043` flipped `OPEN → FIXED`, two new session-log feed entries, and the latest-commit
pointer (`f85c1a12` → `90bb6aea`). So the "0 warnings" was a **false-green**: the committed JSON on
`main` was content-stale while the reporter said it was fresh.

The cause: `--drift` validates **structural surfaces** (cog/setting/env-var counts — the "64 cogs
validated" line) but is **blind to the content feeds it regenerates** — `ideas`, `bugs`, the
`sessions` feed, `bot_changelog`, and the `meta.commit` pointer. Those are exactly the feeds that
drift continuously as parallel sessions add ideas, close bugs and write session logs, and exactly
what the cadence regen exists to refresh. The reporter under-reports on its own payload.

## Why this matters (and why it's distinct)

The generated-artifact freshness umbrella (`check_generated_artifacts_fresh.py`, PR #1027)
**delegates `dashboard.json` freshness to this very reporter** — so this blind spot propagates up
through the whole umbrella. Every non-cadence session that trusts a green `--drift` to skip the regen
is trusting a signal that cannot see most of the drift. This is the same class as the Q-0120
false-green rule ("a green check that contradicts visible evidence is a bug in the *check*"): here
the evidence is the regen's own non-empty diff.

Distinct from its neighbours: the **pinned-feed-contract** idea (#1920 and follow-ons) validates feed
*schema/shape* at render time; this is about feed *staleness vs. source* at commit time. The
**refresh-coalesce-loop** idea attacks regen *churn volume*; this attacks the *detector's coverage*.

## The proposed guard (cheap, docs-only to specify; tooling to build under Q-0105)

Extend `--drift` to diff the content feeds against a fresh in-memory export, not just the structural
counts: compare the serialized `ideas` / `bugs` / `sessions` / `bot_changelog` arrays and the
`meta.commit` pointer, and emit a warn-only line per drifted family (same warn-only, never-blocks
contract it has today). Keep the 64-cog structural check — just stop it from being the *only* thing
that can raise a warning. Smallest viable version: hash each feed array in the committed JSON vs. a
dry-run export and warn on mismatch, so a session gets "ideas feed 1 entry behind" instead of a
misleading `OK ✓`.

No runtime, no CI gate, no bot behaviour — a read-only dev-tooling change plus a line in the drift
report. It makes the cadence-freshness loop honest between passes.

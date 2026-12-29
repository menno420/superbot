# Idea — split volatile build-metadata out of the committed dashboard export

> **Status:** `ideas` — capture only. **Not a plan, not approval.** Session idea
> (2026-12-29, Q-0089, from the band-#2850 reconciliation pass). Workflow/tooling.
> Quick-win, disposable (Q-0105).

## The observation

`scripts/export_dashboard_data.py` writes committed artifacts
(`dashboard/data/dashboard.json`, `botsite/data/site.json`, `botsite/site/data.js`,
`botsite/data/console.json`, `disbot/data/json/whats_new.json`). The reconciliation
routine regenerates them on cadence, and every session that touches structure also
reruns the export.

This pass, `check_dashboard_data.py --drift` reported **`OK ✓ (0 warnings; 64 cogs
validated)`** — i.e. **no structural drift** — yet the export still produced a
**552-insertion / 552-deletion diff** across four files. Most of that diff *is* real
content (new session-log feed entries, the new idea count, etc. — the content-feed
churn the neighbour idea below documents). But a **guaranteed non-zero floor** sits
under it regardless: the per-run wall-clock `meta.generated_at` and the
`meta.build.{commit,subject,committed_at}` fields are rebaked to "now" / HEAD on every
invocation, so even a regen with **zero content change** still produces a diff.

The consequence: a committed-payload diff can **never** mean "nothing changed" — the
metadata floor masks the answer. `git diff` / `git blame` on these artifacts can't
cheaply distinguish a real content change from a no-op regen, and a refresh that had
nothing structural to say still opens a PR and burns the Code Quality matrix (the cost
the coalesce-loop idea below quantifies).

## The shape of a fix (for a later planning pass to size)

Make the committed artifact change **only when the structural payload changes**:

- **Option A — derive, don't bake.** Drop `generated_at` from the committed JSON and
  have the site/dashboard display the *latest commit timestamp* of the data file (or
  the build's own commit) at serve/build time. The "when was this data current?"
  signal is preserved without a wall-clock that moves every run.
- **Option B — segregate volatile fields.** Keep a tiny sidecar (`*.build.json`, or a
  single line in `data.js`) for `generated_at` / `build.commit`, so the large payload
  files stay byte-stable across no-op regenerations and only the sidecar churns.

Either way the gate becomes: *regenerate freely, but a committed payload diff means a
real change*. This pairs naturally with the existing `check_dashboard_data --drift`
reporter, which already computes the structural delta the commit should reflect.

## Why it's worth having (and the honest bound)

- **Meaningful diffs / blame** on generated data, and smaller commits — a modest but
  every-session win, not reconciliation-only.
- **Bound / risk:** the website may already render `generated_at`; Option A must point
  it at a real substitute before the field is dropped, so this is *not* a blind delete.
  Verify no consumer reads `meta.generated_at` as a hard dependency first. Disposable
  per Q-0105 if the churn turns out to carry signal someone relies on.

## Dedup note — positioned against two live neighbours

- `dashboard-refresh-coalesce-loop-2026-07-25` attacks the **count** of refresh PRs
  (producer side). This idea is its natural precondition: a byte-stable no-op payload
  means a refresh with no real change produces **no diff and no PR** — fewer PRs fall
  out for free.
- `dashboard-drift-reporter-content-feed-blindspot-2026-12-28` improves the
  **detector's coverage** (teach `--drift` to see content feeds). This idea is on the
  **artifact** side: make the committed payload itself honest, so the diff is the
  signal rather than something a detector must reconstruct.

Neither proposes segregating the volatile build-metadata so the payload is byte-stable
on a no-op regen — that specific mechanism is this idea's contribution. Also distinct
from `ledger-guard-benign-lag-vs-drift-2026-06-14` and
`control-plane-marker-staleness-guard-2026-07-27` (both marker-freshness, not exports).

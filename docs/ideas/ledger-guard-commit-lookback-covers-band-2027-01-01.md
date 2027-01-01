# Idea — the ledger guard's commit look-back must cover the whole band, not `window × 4` commits

> **Status:** `historical` — ✅ **IMPLEMENTED 2027-01-01** (band-#2970 reconciliation pass) for
> `scripts/check_current_state_ledger.py`. Source code wins. The generalization below (audit the
> other `_git_merged_pr_map` callers for the same heuristic) is the remaining open part.

## The friction (observed this pass, 2027-01-01, band-#2970 reconciliation)

`band_window(marker)` (idea `ledger-window-scale-to-marker-2026-06-19`) already sizes the check to
"PRs merged since the marker". But the *count* it produces is a **PR count**, while
`_git_merged_pr_map(limit)` turns that into a **commit look-back** of only `limit * 4` commits — an
implicit "≤ 4 commits per PR" assumption. That assumption breaks the moment a band contains
squash/merge PRs that carry large branch histories.

Concretely: the band since #2941 was only **7 PRs**, so `band_window` returned the 15 floor and
`find_missing(15)` read `15 × 4 = 60` commits. But two of those PRs (#2947 "Release reviewed SuperBot
integration" and #2953) each folded 50+-commit branches, so the 7-PR band spanned **~80 commits**.
#2945 sat at commit position ~77 — past the 60-commit edge — and the guard reported **"6 merged PR(s)
newer than the marker"**, silently dropping #2945, even though `band_window`'s own internal count
(which reads `DEFAULT_WINDOW × 6` PRs) *did* see it. A near-miss of the same false-green class the
range-scope fix (`ledger-checker-range-scope-2026-06-13`) and the window-scale fix already closed —
this time hidden not past a PR-count edge but past a **commit-count** edge.

## The improvement (the shipped half)

`find_missing` now reads the same generous `_git_merged_pr_map(max(window, DEFAULT_WINDOW * 6))` map
`band_window` uses, and always includes the **entire band above the marker** (the benign-lag list the
reconciliation pass must record) plus a `window` look-back **at/under** the marker for genuine drift.
The band can no longer be truncated by a commit-count edge. `main`'s subject-render map was widened to
match so a band-member beyond the narrow edge still prints its merge subject instead of
"(no merge commit found)". All 22 `test_check_current_state_ledger.py` cases still pass (their PR
numbers sit below the real marker, so they exercise the unchanged below-marker look-back path).

## The remaining open part (the generalization — why this is worth an idea, not just a fix)

The root cause is the **`limit * 4` commits-per-PR heuristic inside `_git_merged_pr_map`**, and that
helper has siblings. Any checker that reaches for "recent merged PRs" through a PR-count window shares
the latent bug: a fast band of large-history PRs can hide an older member past the commit edge.
Candidates to audit for the same assumption: `check_reconciliation_due.py` (cadence boundary
detection), any cadence/band tooling that greps `git log` by a fixed count, and the dashboard export's
changelog window. The durable fix is to make the boundary **band-aware at the source**: let
`_git_merged_pr_map` accept an optional `since_pr` so callers ask for "every merge newer than #N"
directly and never re-derive a fragile commit multiplier. Centralizing it once removes the footgun
from every current and future caller.

## Why it is worth having

This pass proved the heuristic fails in the field, not just in theory — it dropped a real merged PR
from a routine reconciliation run. The guard exists precisely to replace the manual per-PR `git log
--grep` sweep; a guard that silently undercounts on large-history bands quietly hands that work back to
whoever is paying attention. Fixing the class (not just this instance) keeps the self-auditing loop
honest as band velocity and PR size both grow.

*(Friction→guard, Q-0194: the shipped half is a checker guard — "free to ship now" — so it landed with
this pass. The generalization is a grooming candidate for a later session.)*

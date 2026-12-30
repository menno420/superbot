# Serving-revision tracker — reconcile the Stability baseline against live deploy evidence

> **Status:** `ideas` · raised 2026-12-30 (Q-0107 reconciliation for #2944, Q-0089)
> **Subsystem:** none (operations / reconcile tooling)
> **Provenance + reliability:** proposal only. If built, it ships with the adopt-freely
> header (Q-0105): *unverified — confirm its extraction against #2838 a few times before
> trusting it; delete it if it proves unreliable over multiple sessions.*

## The friction (concrete, this pass)

The current-state **Stability baseline** names a *serving revision per service* (worker /
dashboard / site SHA) plus which recent merges were SKIPPED. That is a live fact, and it
lives **only** in owner comments on [#2838](https://github.com/menno420/superbot/issues/2838),
scattered across one comment per merge. To reconcile it this pass I had to read eight #2838
comments and hand-assemble: *serving worker `f6f5a9e5` (#2935), dashboard `1f1c3983` (#2936),
site unchanged `8364643a`; #2937/#2938/#2941 all three services SKIPPED.* The previous pass's
baseline still read `7109bcf4` / `46c2e1a7` (#2913/#2915) — i.e. the serving state had moved
two supervised deployments on and the baseline had silently drifted a whole band behind.

This is a different drift axis from the open-PR supersession/fold cluster
(`held-draft-supersession-signal`, `folded-component-pr-close-signal`,
`ledger-checker-release-fold-awareness`): those are about *which open PR is already shipped*;
this is about *which merged PR is actually serving*, and whether the baseline prose says so.

## The idea

A warn-only `scripts/check_serving_revision.py` (or a sub-check of `check_loop_health.py`,
which already reads live GitHub via `gh`) that:

1. Reads the most recent #2838 owner comments via `gh api`.
2. Extracts the per-service serving SHAs and the latest "SKIPPED" merge numbers from the
   owner's own structured close comments (they already follow a stable shape:
   `Serving worker <sha>, dashboard <sha>, site <sha>` / `All three services ... SKIPPED`).
3. Prints what the Stability baseline *should* assert, and flags when the SHAs it finds do
   not appear in current-state.md — so the reconcile pass (and any session) sees at a glance
   that the baseline is a band behind, instead of trusting stale prose.

Never edits, never closes, never blocks — advisory, exactly like the loop-health probe.

## Why it's worth having

The reconcile pass is the one place the deploy state is supposed to land in durable docs, and
it is the place the drift keeps appearing. A deterministic extractor removes the eight-comment
hand-reconstruction and makes "the baseline is stale" a visible signal rather than something a
careful reader happens to catch. Grounded in a real, repeated miss (the baseline was a band
behind this pass; the #2914 pass had to correct it late from the same #2838 source).

## Dedup

Checked against `held-draft-supersession-signal-2026-12-30`, `folded-component-pr-close-signal-2026-12-30`,
`ledger-checker-release-fold-awareness-2026-12-29` (all PR-disposition, not deploy-state),
`control-plane-marker-staleness-guard-2026-07-27` and `reconcile-open-pr-staleness-classifier-2026-06-22`
(marker/PR staleness, not serving SHA). No existing idea covers serving-revision-vs-baseline drift.

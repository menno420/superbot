# Idea — held-draft supersession signal (topic overlap with shipped ledger entries)

> **Status:** `ideas` — captured 2026-12-30 (Q-0089) by the band-#2880 Q-0107 reconciliation pass.
> **Subsystem:** operations / tooling (the reconciliation routine, Q-0125 open-PR disposition).
> Size: small, stdlib, advisory, disposable (Q-0105). Source code + merged PRs win over anything here.

## The gap this pass hit

The open-PR set has grown a **stack of owner-held `codex/*` HOLD drafts** — this pass counted
eleven: #2729, #2733–#2735, #2740, #2760, #2770, #2809, #2812, #2818, #2834, #2836, several of
them two-to-three weeks old (#2729 from 27 December). The reconciler correctly **leaves the
owner's PRs**, so each pass simply re-lists them untouched.

But a subset of that stack is specifically about **OpenAI model retirement, per-hop funding and
explicit Luna transport** (#2733 "Guard retired OpenAI routes", #2740 "Luna migration", #2760
"Reconcile held AI drafts, guard retirement", #2812 "Stop retired OpenAI dispatch at the gateway",
#2834 "Luna transport", #2836 "Verify retirement guard and explicit Luna transport") — and that
exact topic has now **partly shipped twice from other branches**: #2844 (text answers moved off the
retiring models, Luna defaults) last band, and #2858 (AI model tiers, retired-model answers routed
by tier) this band. So some held drafts are plausibly **superseded by shipped work**, yet nothing
surfaces that — the owner would have to re-read six draft bodies against two merged ledger entries
by hand to know which still carry unique value. The existing
[`reconcile-open-pr-staleness-classifier`](reconcile-open-pr-staleness-classifier-2026-06-22.md)
buckets open PRs by **age / CI / label** — it is **topic-blind**, so it cannot raise this.

## The idea

A warn-only, owner-facing **supersession signal** on the reconcile pass: for each open HOLD/draft
PR, extract its topic terms (title + head-branch slug — e.g. `retirement`, `luna`, `funding`,
`provider`) and check whether a **ledger entry merged since the PR opened** names the same terms. If
so, print one advisory line — `#2834 (luna-transport) may be superseded by shipped #2844/#2858 —
owner: reconcile or close`. It never closes anything (owner-held, Q-0125) and never blocks (exit 0);
it just converts a silent three-week draft stack into an **early "these may now be redundant"
readout** the owner sees at the gate instead of discovering cold. This is the natural complement to
the age/CI classifier (topic axis vs. freshness axis) and feeds the Q-0125 disposition step's
"leave the owner's — but tell the owner why one might not be needed" half.

## House-style notes for the executor

- Reuse the GitHub REST access pattern in `band_pr_status.py` / `check_loop_health.py` (the
  `gh`-absent stdlib-REST fallback), so it runs in-container without `gh`.
- Topic terms: cheap token overlap between the PR title/branch and the `Recently shipped` ledger
  bullets merged after the PR's `created_at` — no NLP, just a shared-keyword hit list the owner
  confirms. Keep the keyword list tiny and visible (retirement / luna / funding / provider /
  migration) rather than clever.
- Mark it `unverified` per Q-0105: confirm its overlap calls against a few real passes (false
  "superseded" on an unrelated same-word PR is the failure mode) before trusting it; carry the
  "delete this if it proves unreliable" header. → relates `scripts/band_pr_status.py` · the
  reconciliation routine · `reconcile-open-pr-staleness-classifier-2026-06-22.md`.

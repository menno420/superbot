# Idea — folded-component-PR close signal (deterministic open-draft disposition after a release merges)

> **Status:** `ideas` — captured 2026-12-30 (Q-0089) by the band-#2910 Q-0107 reconciliation pass.
> **Subsystem:** operations / tooling (the reconciliation routine, Q-0125 open-PR disposition).
> Size: small, stdlib, advisory, disposable (Q-0105). Source code + merged PRs win over anything here.

## The gap this pass hit

The open-PR set carried four `codex/qa30-*` **drafts** — #2889, #2891, #2893, #2894 — that are
still open, yet the release candidate #2892 that shipped them had already **merged** this band. I
know they shipped not by guessing topic terms but because #2892's body says so literally: *"Single
combined review target for #2888, #2889, #2890, #2891, #2893, #2894 and the dashboard approval
fixes."* Once #2892 merged, every number in that list is provably on `main`, so the four that are
*still open as drafts* are definitively superseded — their only remaining value is as review
evidence, and the owner has no surfaced signal telling him they are safe to close. The reconciler
correctly **leaves the owner's PRs** (Q-0125), so each pass just re-lists them untouched and the
stack grows.

This is a different, **deterministic** axis from the two existing ideas, and it is their natural join:

- [`held-draft-supersession-signal`](held-draft-supersession-signal-2026-12-30.md) matches **topic
  terms** between an open draft and a shipped ledger entry — fuzzy, can false-positive on shared
  vocabulary, and fires even when no fold relationship exists.
- [`ledger-checker-release-fold-awareness`](ledger-checker-release-fold-awareness-2026-12-29.md)
  parses a release candidate's `Includes #A #B …` list to record the band's **ledger** accurately
  (did the folded PRs land?).

Neither crosses that same fold list against the **open-PR set**. The result is the one case with a
**zero false-positive rate**: a PR number that a merged release body explicitly folds *and* that is
still open is superseded by definition, not by inference.

## The idea

A warn-only, owner-facing **folded-component close signal** on the reconcile pass:

1. Reuse the release-fold parser from `ledger-checker-release-fold-awareness` (`Includes #A #B …`,
   `combining #A–#B`, `combined review target for #A, #B and #C`) on each **merged** release
   candidate in the band.
2. Cross-reference each folded PR number against the **open** PR set (the Q-0125 disposition list
   already fetched this pass).
3. For every folded number still open, print one advisory line —
   `#2893 is folded into merged #2892 (shipped) — owner: safe to close`.

It never closes anything itself (owner-held, Q-0125) and never blocks (exit 0). It converts the
silent, ever-growing stack of shipped-but-open component drafts into an explicit, provable
"these four already landed via #2892 — close them" readout the owner sees at the gate. This is the
disposition-step actuation of the fold-awareness parse: fold-awareness answers *did it land?*; this
answers *is the open PR for it now redundant?*

## House-style notes for the executor

- Reuse the GitHub REST access pattern in `band_pr_status.py` / `check_loop_health.py` (plain `gh
  api`, stdlib `json`); no new dependency.
- Share the fold-body regex with `ledger-checker-release-fold-awareness` so there is one parser, not
  two that drift (the Q-0200 same-name-shadow lesson applied across modules).
- Disposable (Q-0105): confirm the parse against the #2892 and #2913 bodies first (both enumerate
  their folds), and delete it if release-fold squashes stop being how this repo ships.
- Pure reporting, so it can land free-to-ship (docs/tooling), unlike a checker that gates CI.

→ relates `scripts/band_pr_status.py` · the reconciliation routine (Q-0125 disposition) ·
`held-draft-supersession-signal-2026-12-30.md` · `ledger-checker-release-fold-awareness-2026-12-29.md`.

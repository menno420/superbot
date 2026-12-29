# Ledger checker: see PRs folded into a release candidate, not just main's commit subjects

> **Status:** `ideas` — captured 2026-12-29 (Q-0089) from the band-#2820 reconciliation pass.
> **Subsystem:** operations / tooling (the reconciliation routine). Disposable guard (Q-0105).
> Source code + merged PRs win over anything here.

## The gap this pass hit

This band landed as one squash **release candidate** (#2830) that folded ~20 feature PRs
(#2807–#2829) — its body enumerated them: `Includes #2807 #2808 #2810 … with follow-ups #2825
#2826 #2827`. The GitHub API reports every one of those as **`merged`** (their head branches
merged into the integration branch, and GitHub marks the PR merged), yet **none of their PR
numbers appear as distinct commit subjects on `main`** — only #2830 does.

`scripts/check_current_state_ledger.py` finds merged-but-unrecorded PRs by grepping `main`'s
commit subjects (`Merge pull request #N`, `(#N)`). So this pass it flagged **only #2830** as newer
than the marker and reported the whole band "present", even though #2807–#2829 were not yet in the
ledger. Here it was **benign** — the reconcile pass records the band from the release body anyway —
but it is a real blind spot: if a future squash-release folded a PR that carried genuine drift
*at or under* the marker, the git-subject checker would never see that number at all, and
`band_pr_status.py`'s git half would mark it absent-on-main while the API said merged. The
`#763`-class false-green risk (Q-0120) reappears through a door neither existing guard watches.

## The idea

Teach the reconciliation tooling to be **release-fold aware**: when a PR body matches a
release-candidate enumeration (`Includes #A #B …`, `combining #A–#B`, `replaces separate merges of
#A, #B and #C`), parse the folded PR numbers and treat them as **landed via the release PR**. Two
concrete payoffs, smallest first:

1. **`check_current_state_ledger.py`** — when a flagged release PR's body enumerates folded PRs,
   print them under it (`#2830 folds #2807–#2829`) so the recording step can't miss a component PR
   that never appears as its own commit subject.
2. **`band_pr_status.py`** — add a `folded-into #N` class so a PR the API calls `merged` but git
   can't find on `main` is reported as *folded*, not ambiguously *absent* — removing the hand
   cross-reference this pass did by reading the #2830 body.

Additive, offline, stdlib-only, disposable (Q-0105): confirm its parse against a few real release
bodies before trusting it, and delete it if release-fold squashes stop being a pattern. → relates
`scripts/check_current_state_ledger.py` · `scripts/band_pr_status.py` · the reconciliation routine.

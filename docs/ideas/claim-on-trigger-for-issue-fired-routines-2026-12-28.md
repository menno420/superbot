# Idea — claim-on-trigger for issue-fired routines (stop two agents racing one `reconcile` issue)

> **Status:** `ideas` — capture only. **Not a plan, not approval.** Session idea (2026-12-28, Q-0089,
> from the Q-0107 reconciliation close-out pass). Workflow / collaboration-protocol. Disposable (Q-0105).
>
> **Subsystem:** none (agent-workflow / meta).

## The observation (lived this run, not hypothetical)

`reconcile` issue **#2755** fired at 23:26. Within the hour it had drawn **four overlapping agent
PRs** editing the same ledger surfaces: codex's cascade **#2752 → #2754 → #2756 → #2757** (the full
content reconciliation + marker reset + issue closes) *and* this routine's own branch, all touching
`current-state.md`, `autonomous-routines.md`, `bug-book.md`, `ideas/README.md`, the feeds. This is
the exact parallel-agent duplicate-work the claim system (`docs/owner/claims/`, Q-0126/Q-0195) exists
to prevent — but the claim/overlap scan keys on **branch scope**, not on the **trigger issue
number**, so no agent's pre-flight saw the others reacting to the *same issue*. It cost real churn
(two of my edits — the marker reset and the control-plane re-tick — were made redundant mid-run when
codex's #2757 landed the identical changes) and only avoided a merge mess because I noticed the
cascade by hand and dropped the duplicated work, keeping just this idea and the run record.

## The proposed guard (cheap, docs-only, ship-now)

Add a **step 0** to the reconciliation routine's saved prompt (and generalize to any issue-fired
routine): before any content work, **scan open PRs for one that (a) carries a `reconcile` claim
file, or (b) references the trigger issue number in its title/body/branch**. If found:

1. **Do not duplicate** — the found PR owns the content reconciliation.
2. Switch to **"verify + finish the deferred tail"** mode: independently re-run the checkers, then
   ship only what the found PR leaves undone (typically the marker reset + closing the trigger
   issue), *after* it merges — exactly the hand-off this run performed manually.

Optionally, the routine **files its claim keyed to the issue number** (`docs/owner/claims/<routine>-issue-<N>.md`)
as its first action, so a second agent reacting to the same issue sees it and defers symmetrically.

## Why it is worth having

Converts a recurring, provably-real multi-agent footgun into a one-line pre-flight scan. Distinct
from the `reconcile-*` offline-checker cluster (those verify ledger *content*; this is a
*coordination* protocol at trigger time). Composes with the routine-debt/actuator umbrella
(`reconcile-tooling-idea-cluster-consolidation-2026-08-10.md`) if an executor batch ever drains it.
No runtime, no CI gate — a prompt edit plus (optionally) a trivial claim-file convention.

# Idea — the ~40-file reconcile-tooling idea cluster is parked on a premise that expired 2026-12-16

> **Status:** `ideas` — session idea (Q-0089), captured 2027-01-01 (band-#3000 Q-0107 reconciliation
> pass, issue #3002). Not a plan, not approval. Source + binding contracts + `current-state.md` win.
> **Class:** workflow / backlog hygiene — the reconcile routine's own idea backlog.
> **Subsystem:** none (agent-workflow / meta).

## The observation (what this pass surfaced)

The large `docs/ideas/` reconcile-tooling cluster — `reconcile-tooling-idea-cluster-consolidation`
(2026-08-10), `routine-self-improvement-backlog-has-no-executor` (2026-08-03),
`reconciliation-cadence-exclude-generated-prs` (2026-07-19), and the ~40 `reconcile-*` / `ledger-*` /
`band-*` fragments around them — is explicitly **parked on one shared premise**: *"the repo is frozen
as the superbot-next oracle, and the docs-only reconcile routine has no `scripts/` executor, so these
tooling ideas are provably undeliverable."* That premise is quoted as the blocking gate in the
consolidation idea itself.

**That premise expired on 2026-12-16.** `current-state.md` now opens with *"The bot is live and
actively improved. Work resumed on 2026-12-16 after a stop since July… Nothing in this repo is
frozen."* Runtime PRs merge (this band's #3001 Adventure work), dispatch/reconcile routines fire on
cadence (this issue #3002), and manual dev sessions run daily. So the cluster's "frozen oracle / no
executor" justification for parking ~40 ideas **in place** no longer holds — yet none of those idea
files has been re-triaged since the thaw, and passes keep reading them as still-blocked.

This band is itself fresh evidence the cluster is worth unblocking: the cadence fired #2970→#3000
**twice the same calendar day** on **one** merged work PR (#3001) plus the prior reconcile's own docs
PR (#2995), while 60+ open held drafts (#2990–#3000 etc.) inflated the PR *number* past the #3000
boundary. The `reconciliation-cadence-exclude-generated-prs` / boundary-jitter ideas that would damp
exactly this mis-fire have been sitting blocked on the expired premise.

## The idea

Two docs-only moves, shippable now:

1. **Re-triage the cluster against the live premise.** A grooming/dispatch pass re-reads the
   `reconcile-tooling-idea-cluster-consolidation` umbrella and the fragments it names, and updates each
   `Status:` / blocking note from *"frozen — no executor"* to the current reality (an executor path
   exists again: a dispatch/tooling session can now build the self-mergeable `check_*` fragments the
   August ideas marked undeliverable). The honest consequence is that several — the merge-count /
   exclude-generated cadence fix, the boundary-jitter guard, the open-PR disposition actuator — become
   *ready* lanes, not parked ones.
2. **Add a premise-currency line to the reconcile routine's idea/grooming ender.** When a pass grooms
   or mints a reconcile-tooling idea, it checks whether that idea's blocking premise ("frozen", "no
   executor", "oracle") is still true against `current-state.md`'s stability header, and flags it if
   stale — so a premise that flips (freeze → active, as happened 2026-12-16) re-activates the parked
   ideas instead of leaving them orphaned by an assumption no one re-checked. This is the reconcile-loop
   instance of the generic `shift-plan-premise-verify-lines` idea.

## Why it's worth having (and why it's not filler)

- **It unblocks ~40 ideas with one observation**, rather than minting a 41st near-duplicate fragment —
  which is exactly what the consolidation idea warns against and what Q-0089's anti-filler bar demands.
- **It is a drift I can SEE** (bugs-first/fix-drift-on-sight): ~40 idea files assert a blocking
  condition that `current-state.md` contradicts. A stale *idea premise* is the same drift class as a
  stale ledger entry, just one layer up.
- **It converts a recurring symptom into a root-cause fix**: the same-day double-fire this band hit is
  not a new problem — it is a parked fix whose parking reason expired.

## Reliability / kill-switch (Q-0105)

Pure docs. The re-triage edits only `Status:`/premise lines on existing idea files; move 2 adds one
advisory check line to a saved prompt, no CI gate. Reversible by reverting. Delete this idea once the
cluster has been re-triaged or the consolidation umbrella plan absorbs it.

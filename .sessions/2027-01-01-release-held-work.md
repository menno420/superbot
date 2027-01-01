# 2027-01-01 — Release the held work

> **Status:** `complete`
> **📊 Model:** Claude

Owner, live, 1 January 2027: release everything that is unreleased, and find out why it keeps sitting.

## What happened

One release, #3008, with each PR as a merge parent: #2975, #2979, #2981, #2976, #2977, #2969, #2967, #2727, #2729, #3007.
The role stack (#3000) is a separate release because it has a migration and pauses rules saved without a role ID.

## Why work kept sitting

- **Corrected on 1 January:** this card first said that Codex and GPT sessions do not load the rule. Wrong:
  `AGENT_ORIENTATION.md` sends every agent to `.claude/CLAUDE.md`, and two GPT cards of 30 December name Q-0292.
- Those two cards pass a hold on in their handoff prompt all the same ("Preserve the absolute hold on main, deployment",
  `2026-12-30-qa30-recovery.md`; "No ... main merge, release", `2026-12-30-qa30-probes.md`). Only these two were read, and who set the
  hold first is not known.
- Two pages support holding: `AGENT_ORIENTATION.md` ("Respect explicit holds and release restrictions") and `NEXT-TASKS.md`
  ("A release needs its own authority"). Proposed to the owner, not answered: a hold in a handoff prompt expires unless he
  renews it, and those two lines change with it.
- Auto-merge arms on `claude/*` branches only, so `codex/*`, `verify/*` and `dependabot/*` PRs need somebody to merge them.
- Each coordinator stacked the next held PR on the last one, and approvals were treated as expiring with the session.

## Verification

Codex reviewed the combined head `c9a1e406` and found nothing. Ruff, format, mypy, strict architecture, consistency, audit
and docs checks pass. Database tests pass on disposable PostgreSQL. Full suite: 20,857 passed, 540 skipped. Not tried in Discord.

## Context delta

- **Needed but not pointed to:** the release state of #3001 and #3004; `current-state.md` said held, Railway said live. Fixed.
- **Decisions made alone:** one restart for ten PRs; two behaviour changes go live as built (a demoted member's Help and
  Back buttons are refused on protected panels; leaving the server removes a member from a shared adventure for good).
- **⚑ Self-initiated:** none

💡 Session idea: a check that lists every open PR with green CI older than a day and names who can merge it, so a held
pile is visible before it reaches sixty.

## ⟲ Previous-session review

The adventure party session (#3004) shipped, deployed and said what it had not tried. The reconciliation pass before it
recorded #3001 as held without reading Railway, which is how the ledger went wrong.

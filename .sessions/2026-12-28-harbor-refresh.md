# 2026-12-28 — Refresh dashboard access for role acceptance

> **Status:** `ready`
> **Run type:** owner-directed

## Findings and checks

Recovered the final Discord checks in the [role certificate](../docs/planning/feature-completion/units/role.md).
Verified worker and panel on #2779 and site on #2775. Reproduced an older owner list after
reload. Both account pages now offer the existing Discord sign-in flow without signing out first.
Python 3.10 offline copy with current changed files, 297 dashboard tests passed. GitHub connector
branch because shell DNS failed. Branch search and open PR checks cannot see unpublished work.

## Follow-up verification

#2789 merged at 8f37d980 after applicable checks passed. Panel succeeded, worker and site
skipped. Local full run had 29 time-zone failures, all passed on rerun with existing IANA data.
#2790 addresses accidental draft loss observed in the demo. No persistent browser storage.
A separate regression test yielded during the first database write. Before the guard both
editors saved. After it just one wrote, a later fresh edit succeeded and cancellation released
the menu. 398 dashboard and editor tests passed together in the offline copy. No new schema.
Live owner refresh, member outcomes and final release checks are separate from these results.

## Release and live checks

#2790 merged at 36ce5668. Dashboard deployed, worker and site skipped. Copy, cancellation,
360px Games, simulated posting and destination reset passed in the production demo. See the
role record for the exact sequence. Refresh picked the active member in Discord web. The
older dashboard identity was the owner, whose saved Discord login had expired. After the worker restart an ordinary member opened Roles, Community and Help on one
public response. Search and Back reused a single private message, dismissed after the test.
No real menu or role created in this run. Resume after owner sign-in. Check the authenticated list before
starting the round trip or live chat test.

#2791 merged at 87e1d41d after applicable CI passed. Worker succeeded. Panel and site skipped.
Combined offline Python 3.10 run with existing time-zone data passed 19,554 tests with
236 skips and two expected failures. Strict architecture had zero errors and 35 existing
warnings. Counts include the focused tests. Reviewed the separate PR diffs for unintended
scope changes. Remote branch search cannot rule out unpublished work.

## Authenticated follow-up after #2793

Separate owner authentication completed. The server appeared under You own it. The live
AI draft, private cross-account refusal, explicit publication and two-way editing passed.
See the role record for the message, dismissal, stale saves and removal checks. No change
to providers, levels or limits. Master off and natural language on restored. A routine XP
level-up occurred during testing.

A style-only follow-up got a name error. The model arguments were not captured. The offline
regression covers repeated choices and an omitted revision flag when the user explicitly
asks to change a draft. Unrequested new names remain refused. The hourglass on two other
mentions denotes cooldown, not a queued operation. The repeat after cooldown passed on #2795.

## Live closeout

- Live single-message draft → conversational dropdown revision → same preview → Post passed.
  The website and Discord submitted competing edits. One succeeded, one was refused, and
  the member saw only the winning version. Both temporary posts and all four roles removed.
- #2797 recovery guidance and #2798 transient membership retry deployed. Guide after restart
  gave a private expiry reply. The fresh editor was empty. No draft was resumed.
- #2796 superseded by #2799 after checkout stalled. The public single-result path worked,
  but Back opened a hub without a role anchor. #2801 fixed that. Re-entry and discard
  succeeded through Help on worker 206cd4ea. #2800 returned from reaction setup in one
  message. Two rapid clicks needed a retry on the final pass. No cause established.
- The emoji chat test reached a private recent-message picker. No binding created.
  Master off and normal messages on confirmed again. No change to providers or limits.
- Combined offline snapshot through reaction work 19,565 passed, 236 skipped, two expected
  failures. Strict architecture zero errors, 35 existing warnings. Final Help change
  382 focused passes and mypy clean. GitHub checks passed on each merged runtime head.
  See the certificate for scope and remaining tests.

## Context delta

- **Needed but missing:** distinguish an old open page from the signed-in session snapshot.
- **Pointed to but didn't need:** migration allocation. No schema change.
- **Discovered by hand:** only the OAuth callback replaces the list.
- **Decisions made alone:** share the refresh link across both server lists without extra scopes.
- **Flagged for maintainer:** repeat rapid transitions and delegated reaction actions.
- **Improvement:** keep restart evidence separate from interrupted draft recovery.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 10 before evidence closeout |
| CI-red rounds | 0 at submission |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |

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

## Context delta

- **Needed but missing:** distinguish an old open page from the signed-in session snapshot.
- **Pointed to but didn't need:** migration allocation. No schema change.
- **Discovered by hand:** only the OAuth callback replaces the list.
- **Decisions made alone:** share the refresh link across both server lists without extra scopes.
- **Flagged for maintainer:** live reauthorization and cross-surface acceptance pending at review.
- **Improvement:** keep restart evidence separate from interrupted draft recovery.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 1 before follow-up review |
| CI-red rounds | 0 at submission |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |

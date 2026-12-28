# 2026-12-28 — Reconcile held AI drafts

> **Status:** `complete`
> **Run type:** manual
> **📊 Model:** GPT-6
> **📍 Venue:** Linux cloud checkout, GitHub connector, synthetic providers and disposable PostgreSQL 16.2. No workstation, production access, paid trials or deployment.

## Previous-session review

[Held PR #2760](https://github.com/menno420/superbot/pull/2760) starts at #2759
(`0e395c2a`). The merge parent is #2740 (`439d8179`). #2733–35 are snapshots
inside that draft. Keep all four originals open. The
[operator handoff](../docs/operations/ai-operator-handoff.md#held-integration-on-28-december)
records ancestry, independent reviews, activation gates, rollback and release order.

## Verification

- Python 3.10.22. First full cloud run during integration had 19,079 passes,
  244 skips, two expected failures and four failures in old evaluation fixtures.
  Corrected assumptions about default migration, provider identity and bounded
  preflight reasons. Fixed a separate setup fake that fabricated a function call.
  The subsequent targeted run including all evaluations passed 2,462 checks.
  Offline smoke 18/18. Image plans only, six Quick and six Quality jobs.
- Simulated 15 January 2027 at the routing clock. Fixed 16 failing tests
  by explicitly selecting an approved successor in success-path fixtures.
  All 2,170 tests in that selection passed. Retired pins still deny.
  Price review compared 7,000 synthetic receipts
  with independently calculated charges. Covered full-request price changes,
  cache lifetimes and worst-case bounds. Inconsistent receipts stay pending.
- PostgreSQL CI selection passed 80 tests. Replayed startup from clean and
  migration 140 with concurrent loaders and retained data under the earlier
  allocation. The final allocation below supersedes it. Racing two synthetic
  deliveries reached the fake SDK once and settled once through the gateway.
- Ruff, formatting and mypy clean. Strict architecture had zero errors and
  35 existing warnings. OpenAI SDK 2.54.0 and Anthropic 0.125.0 were available
  for offline protocol tests. Check final GitHub Actions on the reviewed head.
  The first card intentionally held Code Quality. CI on 0887051b also caught
  the old `anthropic:any-model` readiness fixture. Use a valid route in the
  success case and test malformed and cross-provider routes separately.
  All 38 readiness and B3 checks passed on rerun. No automatic release.

### Integration evidence

- [Actions at 6b285dc1](https://github.com/menno420/superbot/actions/runs/52201067408)
  passed 19,115 checks plus 80 PostgreSQL tests. The cloud suite passed
  19,117 checks twice, once normally and once with the routing clock set to
  15 January 2027. Each had 245 skips and two expected failures.
- Confirmed unchanged baseline defaults across 22 tasks and two providers.
  Opt-in moves 19 OpenAI defaults. Nine IDs stop at the date boundary.
  Exercised 46,464 combinations of workload, role of the task, ceiling,
  requested level, pin, provider and vendor permission.
- Integrated #2761 from main at 90bb6aea after the green run. Preserved
  all 354 telemetry rows and the AI review link in the History demo. The
  combined rehearsal passed 85 PostgreSQL and 271 History and AI tests
  with one skip. A separate disposable combination with #2763 at 940d245b
  passed 81 PostgreSQL tests. Recheck that branch after its History update.
  Use the final PR checks for the landing decision.

### Final migration allocation

- [Owner coordination on #2760](https://github.com/menno420/superbot/pull/2760#issuecomment-8135383444)
  takes priority over the first rehearsal. Word lists use 141. AI funding
  uses 142. Only the unpublished AI SQL moved. Preserve 138–141 as applied.
  After #2762, the updated #2763 at `8df6e68b` contains word lists at 141.
  Keep both database test files in the CI command. Check applied versions
  and tables before replaying the SQL. The upgrade from 141 to 142 with
  two simultaneous loaders and repeat startup preserved an economy balance
  and a word list. The combined PostgreSQL suite passed 86 checks.
- Rebuilt the environment inventory and derived dashboard data from
  reconciled sources. Rollout keys and both funding UUIDs are optional.
  A blank funding key still arms both adapters. Do not populate one to
  satisfy a startup checklist. The operator guide covers activation gates.

## Context delta

- **Needed but not pointed to:** immutable snapshot ancestry inside #2740.
  Recorded in the operator handoff. No broad estate review needed.
- **Discovered by hand:** denied reservations were being counted as provider
  attempts. The meter now wraps only actual SDK submissions. A late prior-period
  debit must be covered explicitly. Added regression checks for both.
- **Decisions made alone:** hold unapproved OpenAI defaults behind the exact
  successor setting, keep staff on standard routes, require explicit vendor
  permission and prefer a refusal over retrying an ambiguous charge.
- **Flagged for maintainer:** funded mode is unsuitable for the shared worker.
  Resolve unsupported paths, identity binding, receipt recovery and correction rounds.
  Current production pins and provider access remain unknown.

## Session idea

Promote the earlier adapter-version idea into the Lab plan. Before any historical
comparison, include an immutable adapter revision alongside the existing SDK
and prompt versions. A future regression fixture should detect a changed wire
format even if model and prompt labels match.

## Run report

- **Outcome:** held implementation, no release. Removed the session claim.
  Migration 142 stays reserved on the draft after #2763 at 141.
- **Owner decisions needed:** separate approval for supported default migration,
  data sharing, capped pilots, worker restart, funding and member activation.
- **Owner manual steps:** none during this session.
- **Next:** review unverified retirement paths first. Preserve the guard even
  if classifier parity fails. Keep supervised Discord acceptance uninterrupted.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 2 in-progress card pushes and a stale readiness fixture on subsequent heads |
| Repo-rule trips | 0 architecture errors |
| New ideas contributed | 1 |
| Ideas groomed | 1 |

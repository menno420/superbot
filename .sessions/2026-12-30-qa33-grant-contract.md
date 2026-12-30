# 2026-12-30 — Grant policy and receipt checks

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** Inspect both action vocabularies and the receipt key.
- **Pointed to but didn't need:** Production database access.
- **Discovered by hand:** Two ordinary earned releases were reserved in the original fixture.
- **Decisions made alone:** Record the proposed Discord change and exclusive intent per target in disposable storage.
- **Flagged for maintainer:** No production bridge, deadline handling or automatic recovery.
- **🛠 Friction → guard:** Exercise both grant orders and two targets sharing a request.

## 📤 Run report

- **Did:** Reproduced XP and tenure failures in job 163518602731. **Outcome:** partial
- **Shipped:** Test-only contract. Peer review led to exact-target lookup. Codex clear at e1599df983. Job 163520386706 passed 84 role tests including 29 receipt cases. No rollout.
- **Run type:** manual
- **⚑ Owner decisions needed:** None for disposable tests
- **⚑ Owner manual steps:** None
- **↪ Next:** Follow the [cutover gates](../docs/planning/role-grants-2026-12-30.md) before proposing a migration.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 1 |
| Repo-rule trips | 1 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |

## Member request follow-up · #2927

A changed-target replay reserved an unintended role in disposable job
163538980055. Bind each request to membership, role IDs and intent. Peer
review recommended both interruption orders, cross-member concurrency
and an isolation guard. Codex identified a race between completion and
the two guard reads. Both now acquire the membership lock first. Peer review
clear at 3bd9fd32 for the fixture only. Retain tombstones during recovery.
See #2927 for final validation. No live conversion.

## Timer follow-up · #2924

The legacy expiry path lost a concurrent renewal in a synthetic interleaving
using its SQL against a local substitute. Disposable PostgreSQL job 163526583170
passed 87 role tests with the proposed deadline and pending lock. Independent
review led to a new request ID after expiry and a late sweep. Codex clear at
46882295b6. The test service assumes trusted timestamps and current authority.
No new migration, activation, conversion or observed incident in a live guild.

## Economy concurrency follow-up · #2925

The normal test run skipped the eight double-press cases with no database.
Neither PostgreSQL job invoked them. The recovery job now runs them as a
separate pytest process against its existing disposable service. All eight
passed in job 163532796606. Peer review confirmed isolation. Codex clear
at 39a9a96481. Synthetic accounts only. No live economy action or schema
change. The suite does not prove delivery after every ambiguous commit.

## Expiry after rejoin

A simulated member rejoined after the deadline with a fresh assignment.
Both a cache miss and a cached holder led to an unsafe removal. Fetch the
member, compare the actual expiry to the join, and retire only that exact
deadline. Keep missing join evidence pending. Recheck renewal before removal.
A changed deadline during Discord removal retains the timer and warns.

44 isolated tests passed, with two cases for PostgreSQL CI. There is no
new schema. A still-running timer at rejoin and a worker race during HTTP
remain unresolved. Keep one worker. This change does not integrate #2884.

Peer review identified ambiguous 404s. Retain the timer unless Discord
specifically reports Unknown Member. Both generic and unknown-guild 404
failed before the change. 48 isolated cases passed after it, including
a changed overdue deadline and a lost cleanup race. Combined with #2929
for a single proposed worker restart. Do not release #2930 separately.

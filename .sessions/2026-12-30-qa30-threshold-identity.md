# 30 December 2026 — Keep role thresholds bound to their selected role

> **Status:** `complete`
> **📊 Model:** gpt-6

## Previous-session review

The coordinator asked for a separate, held investigation. On main 977f451c a four-day time write moved an unrelated level-eight rule from one role ID to another under a shared name. A subsequent stale removal by name cleared XP. Reproduced using the SQL in memory with synthetic inputs.

## Context delta

- **Needed but not pointed to:** Time and level tiers share one storage key. XP alone also stores zero days, so a separate zero-day tier would have no representation.
- **Pointed to but didn't need:** Production, Discord and Railway.
- **Discovered by hand:** On rename the edit form read by ID but the write could create a second row. An old picker passed a name alone. Cleanup and the field update did not share a transaction.
- **Decisions made alone:** Serialize saves per guild, reuse the existing key by ID and compare identities in SQL. Refuse ambiguous existing IDs, cross-ID writes, implicit legacy adoption and unrepresentable zero-day combinations. Clear using the original role ID through transaction cleanup. No migration.
- **Flagged for maintainer:** A name cannot hold separate roles. Existing duplicate rows require operator review. A name-only rule must be removed explicitly before rebinding it. Version conflicts between same-ID edits remain outside this fix.
- **Improvement:** A future schema could separate identity, labels and absence of a time tier. No automatic repair or change of ownership policy here.

## 📤 Run report

- **Did:** Reproduced the baseline with SQLite in memory. Six adapted regression scenarios passed there, with PostgreSQL locking and concurrent interleaving reserved for CI. Added disposable Postgres coverage for collisions, stale clears, legacy identities, renames, races and zero-day safety. Added service and picker checks. All six scenarios passed against real disposable PostgreSQL at 343dd3b4, including concurrent writers. Fixed an exception naming lint failure and prioritized an existing ID over a legacy name in the edit form. Independent checks found additional legacy case collisions, cleanup after defer, renamed receipts and partial setup outcomes. Guarded normalized legacy tiers, verified IDs again for setup and retained a newly created role on conflict so retry can reuse it. Rechecked name-only updates for normalized aliases and kept XP status on unique exact-name semantics. Synthetic checks covered the recovery receipt, retained role ID and legacy names.
- **Shipped:** Branch only. No merge, deployment, production calls, provider or spending changes.
- **Run type:** manual
- **⚑ Owner decisions needed:** Release clearance stays with the coordinator and Menno.
- **⚑ Owner manual steps:** none for repository work
- **⚑ Self-initiated:** none
- **↪ Next:** Check GitHub CI and independent review. After separate clearance, verify a namesake save fails visibly, inspect the original rule by ID after rename and try an old removal picker against a replacement. Verify both awards, cache and audit receipts. Coordinator owns #2838 after release.
- **Coordination:** Claim released. Integrated by the coordinator in #2892 after review at 0c1623e9. Retained both sets of command guards, database tests and telemetry. The connector cannot confirm unpushed claims. No schema rollback needed.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 1 |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |

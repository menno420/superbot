# 2026-12-31 — Raw reaction membership

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2838 and Q-0293. The menu and timer drafts cover different boundaries.
- **Pointed to but didn’t need:** Live Discord and migrations.
- **Discovered by hand:** Unique reactions replaced the original member without checking their join. Normal and verify used cached roles.
- **Decisions made alone:** Preserve the original join through the member turn. For a bound action, require an exact join, a matching fresh Discord read and current cache. Recheck mode and binding before mutation. Reject missing add payloads and protect verify cleanup.
- **Flagged for maintainer:** Raw removals carry no original join. Delayed callbacks before cache lookup, reaction presence, generation and overlapping grants still need coordinated conversion.
- **🛠 Friction → guard:** Exercise stale, denied and missing evidence for both directions.

## 📤 Run report

Held draft #2956 on #2947. Compare from c3cd7fd0 only. Regression run 52984785558 and final head checks on the PR. No live actions, schema change or ownership conversion. The extra member read applies to bound actions only. Supervised acceptance and separate release approval remain open.

# 2027-01-01 — Review old rules before repair

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2984 and the existing shared threshold row.
- **Pointed to but didn’t need:** Previous cleanup permissions.
- **Discovered by hand:** Missing role cleanup can discard unlinked settings.
- **Decisions made alone:** Rehearse exact snapshot comparisons without live callers.
- **Flagged for maintainer:** Preserve both reward settings before a repair.
- **🛠 Friction → guard:** Exercise stale decisions against disposable PostgreSQL.

## 📤 Run report

Held above #2984. No live repair, enrollment, independent writer or grant
history change. New server settings and data changes are outside this work.

Engineering review covered 2d5250e3. Check CI for the final tree.
No permission to merge or activate. Staff review and an audited service
are still required. Preserve the role ID, day count and XP switch together.

A delayed XP callback could still dispatch after staff removed the rule
during the timer check. Recheck the schedule after waits and at dispatch.
Test original stacked crossings and superseding single rewards separately.

Round two covered feb5e689. Independent probes checked 180 combinations.
Timer-wait reproduction went from one stale dispatch to zero. This does
not supply provenance for imported demotions or activate a writer.

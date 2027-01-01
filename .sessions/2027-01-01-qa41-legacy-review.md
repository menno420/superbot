# 2027-01-01 — Review old rules before repair

> **Status:** `in-progress`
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

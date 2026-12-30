# 2026-12-30 — Repost reservation rehearsal

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** See #2838 for live boundaries.
- **Pointed to but didn’t need:** Production database credentials.
- **Discovered by hand:** A simplified two-worker interleaving model allowed two sends in 18 of 20 schedules with process-local checks. Rehearse a committed reservation, cancellation and scoped settlement on disposable PostgreSQL.
- **Decisions made alone:** Use synthetic cases only.
- **Flagged for maintainer:** No migration or production behavior. A reservation is an exclusive dispatch permit, not proof of delivery. The prototype checks the old location only. Full revision, fresh access, original creation, operator recovery, retention and authorization remain open.
- **🛠 Friction → guard:** Keep isolated failure cases in CI.

## 📤 Run report

A simplified two-worker interleaving model allowed two sends in 18 of 20 schedules with process-local checks. Rehearse a committed reservation, cancellation and scoped settlement on disposable PostgreSQL. No migration or production behavior. A reservation is an exclusive dispatch permit, not proof of delivery. The prototype checks the old location only. Full revision, fresh access, original creation, operator recovery, retention and authorization remain open.

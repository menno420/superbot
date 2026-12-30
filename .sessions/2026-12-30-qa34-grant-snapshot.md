# 2026-12-30 — Grant snapshot rehearsal

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** See #2838 for live boundaries.
- **Pointed to but didn’t need:** Production database credentials.
- **Discovered by hand:** PostgreSQL job 163600384901 confirmed an unprotected completion in the test writer. Require a transaction and inject a source write failure. Compare member snapshots before and after commit and erasure with a repeated request UUID across guilds.
- **Decisions made alone:** Use synthetic cases only.
- **Flagged for maintainer:** Disposable schema only. Internal snapshot requires an authorized privacy adapter and string snowflakes before user-facing delivery. No production writer or migration.
- **🛠 Friction → guard:** Keep isolated failure cases in CI.

## 📤 Run report

PostgreSQL job 163600384901 confirmed an unprotected completion in the test writer. Require a transaction and inject a source write failure. Compare member snapshots before and after commit and erasure with a repeated request UUID across guilds. Disposable schema only. Internal snapshot requires an authorized privacy adapter and string snowflakes before user-facing delivery. No production writer or migration.

# 2026-12-30 — Rehearse legacy timer recovery

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** See #2838 for live boundaries.
- **Pointed to but didn’t need:** Production database credentials.
- **Discovered by hand:** Check empty and migration 080 databases, transactional DDL failure, restore on a separate server and legacy writes.
- **Decisions made alone:** Use synthetic cases only.
- **Flagged for maintainer:** No numbered migration or production adoption. Review found no blocker. Real PostgreSQL verification requires CI.
- **🛠 Friction → guard:** Keep isolated failure cases in CI.

## 📤 Run report

Check empty and migration 080 databases, transactional DDL failure, restore on a separate server and legacy writes. No numbered migration or production adoption. Review found no blocker. Real PostgreSQL verification requires CI.

Independent peer and Codex reviews clear at 9ab9685ddb. Both database paths passed in job 163574965463 including restore and restart. This only tests rollback before activation. Post-adoption recovery, export and erasure remain open. No live changes.

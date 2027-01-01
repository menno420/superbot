# 2027-01-01 — Stop repeated expiry after interrupted cleanup

> **Status:** `in progress`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2986 and #2838.
- **Pointed to but didn’t need:** Discord production.
- **Discovered by hand:** Two failed deletes can leave a replayable timer.
- **Decisions made alone:** Fence the exact dispatch before Discord I/O.
- **Flagged for maintainer:** Startup applies migration 144. Hold for approval.
- **🛠 Friction → guard:** Exercise a moderator regrant after a crash.

## 📤 Run report

Held on #2986. No merge, deployment, migration or activation authorized.

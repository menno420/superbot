# 2027-01-01 — Stop repeated expiry after interrupted cleanup

> **Status:** `complete`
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

Reproduced replay after cleanup errors, interruption and timeout. Local
isolated harness, real discord.py with simulated server and storage, 74
checks passed. Independent review identified that internal HTTP retries
can make a final refusal ambiguous. Keep the durable marker on all
post-dispatch errors. Pre-dispatch permission failures remain retryable.
Three additional red probes covered permission loss and visible role
transitions during a dispatch claim. All passed after final revalidation.
See #2988 for CI, PostgreSQL and release boundaries. Role ownership is partial.

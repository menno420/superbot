# 2027-01-01 — Challenge overlap and timer ordering

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2974 cumulative candidate.
- **Pointed to but didn’t need:** Discord or production storage.
- **Discovered by hand:** Contention checks must verify the winning deadline.
- **Decisions made alone:** Include all 24 four-source permutations.
- **Flagged for maintainer:** A fresh authorization per step is required.
- **🛠 Friction → guard:** Observe PostgreSQL blockers before releasing the winner.

## 📤 Run report

52 sequential adapter cases with shared simulated Discord state. 12 two-client
storage contention cases with a protected source and exact winner checks.
No runtime delta above #2974. Release remains held. See #2838 for CI.

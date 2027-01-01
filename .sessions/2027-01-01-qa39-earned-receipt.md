# 2027-01-01 — Verify earned receipt replay

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2971 replay probe.
- **Pointed to but didn’t need:** Live storage.
- **Discovered by hand:** Successful earned replay lost its status.
- **Decisions made alone:** Report only the latest intact confirmed receipt.
- **Flagged for maintainer:** Unknown access and stale revisions need review.
- **🛠 Friction → guard:** Exercise damage and a racing staff hold.

## 📤 Run report

Stacked above #2972. Both original failures reproduced. All 28 receipt
cases passed in disposable PostgreSQL. Independent probes and CI on #2838.
No live writer, migration or release.

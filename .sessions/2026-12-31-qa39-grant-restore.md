# 2026-12-31 — Rehearse populated grant recovery

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2968 and the application pool JSONB codec.
- **Pointed to but didn’t need:** Live storage or production snapshots.
- **Discovered by hand:** Two real connection types disagreed on producer identity.
- **Decisions made alone:** Exclude unspent approvals in synthetic dumps.
- **Flagged for maintainer:** A restored snapshot must stay quarantined.
- **🛠 Friction → guard:** Exercise grant recovery in both driver directions.

## 📤 Run report

Stacked above #2968. Two failures reproduced before the JSONB correction.
PostgreSQL receipt checks passed with the correction. See #2838 for
independent review, Actions and outstanding restore limitations.

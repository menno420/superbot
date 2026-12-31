# 2026-12-31 — Verify membership and committed earnings

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2838 QA37 final checks and Q-0293.
- **Pointed to but didn’t need:** Live storage or dashboards.
- **Discovered by hand:** Generic settlement did not lock earnings.
- **Decisions made alone:** Exercise the new table only in disposable schemas.
- **Flagged for maintainer:** Hold all releases. Role ownership remains partial.
- **🛠 Friction → guard:** Exercise changed eligibility after a reservation.

## 📤 Run report

Stacked on #2964. Independent implementation and integration review.
See #2838 for checks and limitations. No runtime registration or migration.

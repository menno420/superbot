# 2026-12-30 — Protect independent changes during menu recovery

> **Status:** `in-progress`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** See #2838 for live boundaries.
- **Pointed to but didn’t need:** Production database credentials.
- **Discovered by hand:** Both simulated staff changes failed before the patch. Limit lost-response compensation to calls already attempted. 90 isolated checks and Ruff passed on a dependency snapshot.
- **Decisions made alone:** Use synthetic cases only.
- **Flagged for maintainer:** An external change to the same attempted role remains ambiguous. No production ownership conversion.
- **🛠 Friction → guard:** Keep isolated failure cases in CI.

## 📤 Run report

Both simulated staff changes failed before the patch. Limit lost-response compensation to calls already attempted. 90 isolated checks and Ruff passed on a dependency snapshot. An external change to the same attempted role remains ambiguous. No production ownership conversion.

Also protect renewals when a held role's deadline predates or equals the join or membership timing is unknown. Three red cases, 51 passed on the updated service. Timers spanning a rejoin remain ambiguous. A repost now retains the successful link and warns when the old post could not be removed. Four red cleanup cases, 191 builder tests passed. No durable cross-panel reservation. No deliberate outage, forced rejoin or automatic resend.

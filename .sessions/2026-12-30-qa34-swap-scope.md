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

# 2026-12-30 — Daily receipt recovery

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** See #2838 for live boundaries.
- **Pointed to but didn’t need:** Production database credentials.
- **Discovered by hand:** A committed daily reward could leave a member without a receipt after an unconfirmed private edit. Try one private receipt for that same claim and continue staff logging on ordinary failures. Shared hubs never retry delivery. Six failures reproduced, then 40 focused cases and Ruff passed.
- **Decisions made alone:** Use synthetic cases only.
- **Flagged for maintainer:** No reward retry, schema or log routing change. Both deliveries can fail. Hold for explicit worker release.
- **🛠 Friction → guard:** Keep isolated failure cases in CI.

## 📤 Run report

A committed daily reward could leave a member without a receipt after an unconfirmed private edit. Try one private receipt for that same claim and continue staff logging on ordinary failures. Shared hubs never retry delivery. Six failures reproduced, then 40 focused cases and Ruff passed. No reward retry, schema or log routing change. Both deliveries can fail. Hold for explicit worker release.

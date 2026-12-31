# 2026-12-31 — Complete menu intake in disposable PostgreSQL

> **Status:** `in-progress`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2838 QA36 close and Q-0293.
- **Pointed to but didn’t need:** Production migrations.
- **Discovered by hand:** The changed roles alone cannot identify a menu submission.
- **Decisions made alone:** Bind unchanged options in the same transaction.
- **Flagged for maintainer:** No activation. Keep role ownership partial.
- **🛠 Friction → guard:** Exercise delayed callbacks after replacement and moderator intervention.

## 📤 Run report

Held for CI, independent review and separate rollout approval.

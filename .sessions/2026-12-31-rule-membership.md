# 2026-12-31 — Automation rule membership checks

> **Status:** `in-progress`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2838 QA35 close and Q-0293.
- **Pointed to but didn’t need:** Production migrations.
- **Discovered by hand:** The two executor writes bypass the member turn.
- **Decisions made alone:** Capture the original join and verify it again under the shared turn.
- **Flagged for maintainer:** No activation. Keep role ownership partial.
- **🛠 Friction → guard:** Exercise rejoin and role loss during refresh.

## 📤 Run report

Held worker candidate. Verify the exact PR head in Actions.

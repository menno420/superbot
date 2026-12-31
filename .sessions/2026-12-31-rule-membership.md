# 2026-12-31 — Automation rule membership checks

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2838 QA35 close and Q-0293.
- **Pointed to but didn’t need:** Production migrations.
- **Discovered by hand:** The two executor writes bypass the member turn.
- **Decisions made alone:** Capture the original join and verify it again under the shared turn.
- **Flagged for maintainer:** No activation. Keep role ownership partial.
- **🛠 Friction → guard:** Exercise rejoin and role loss during refresh.

## 📤 Run report

#2960. Reviewed both directions, including delayed dispatch, rejoin during
a wait, detached guild, rule changes and identity replacement. A second
review covered the scheduler cutoff and corrected staff guidance. Separate
Codex receipts on cf6a8835 and 1dafd766. Verify final head in Actions.
Hold the worker until fresh release approval. A cutoff cannot establish
independent ownership, earlier eligibility or a durable generation.

# 2026-12-30 — xp-cooldown

> **Status:** `in-progress`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2838 QA34 close.
- **Pointed to but didn’t need:** Live access.
- **Discovered by hand:** Two independent cooldown readers could both award XP. Recheck under the XP row lock including first use, then publish after the turn. No schema change. Hold for supervised release.
- **Decisions made alone:** Synthetic checks only.
- **Flagged for maintainer:** See PR checks and #2838 for acceptance.
- **🛠 Friction → guard:** Exercise failure paths in CI.

## 📤 Run report

Two independent cooldown readers could both award XP. Recheck under the XP row lock including first use, then publish after the turn. No schema change. Hold for supervised release.

# 2026-12-30 — Work receipt recovery

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** See #2838 for live boundaries.
- **Pointed to but didn’t need:** Production database credentials.
- **Discovered by hand:** An unconfirmed result edit after payment could leave a member without a receipt. Detach the paid picker before editing and try one private receipt for the same shift. Five failures reproduced, then three stale timeout writes on the first fix. All 30 cases passed on Python 3.10.
- **Decisions made alone:** Use synthetic cases only.
- **Flagged for maintainer:** No economy replay or new XP writer. Both Discord deliveries can fail. Worker release held for approval.
- **🛠 Friction → guard:** Keep isolated failure cases in CI.

## 📤 Run report

An unconfirmed result edit after payment could leave a member without a receipt. Detach the paid picker before editing and try one private receipt for the same shift. Five failures reproduced, then three stale timeout writes on the first fix. All 30 cases passed on Python 3.10. No economy replay or new XP writer. Both Discord deliveries can fail. Worker release held for approval.

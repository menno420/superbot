# 2026-12-30 — Keep unrelated channels through game cleanup

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** Startup cleanup runs separately from financial recovery.
- **Pointed to but didn't need:** No Railway access or Discord data needed for this review.
- **Discovered by hand:** RPS and Blackjack used category names to schedule deletion of every text child after restart. Blackjack completion and cancellation also swept shared categories.
- **Decisions made alone:** Preserve categories for reuse. After restart leave channels in place because the worker has lost the creation receipts. In a live tournament clean up only the exact channels returned by successful creation.
- **Flagged for maintainer:** A restart or uncertain creation can leave private channels for manual review. No automatic deletion of legacy channels. No production loss established.
- **🛠 Friction → guard:** Added synthetic restart, mixed category, partial creation, failed deletion and empty category regressions. Review CI on the integrated revision.

## 📤 Run report

- **Did:** Prepared game channel safety changes against 6c60ee9c. **Outcome:** partial
- **Shipped:** No production change. Component for #2892 only.
- **Run type:** `manual`
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Independent review and exact revision checks before release clearance.

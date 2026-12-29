# 2026-12-29 — Private Treasury and legacy Inventory buttons

> **Status:** `in-progress`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** The treasury shows both the pool and the clicker's wallet. Restored panels may still include Inventory.
- **Pointed to but didn't need:** No change to payment logic, stored data or command audiences.
- **Discovered by hand:** Both callbacks edited shared sources on 74e96d3d.
- **Decisions made alone:** On shared messages use the existing private followup helper and bind the returned message. Retain private navigation.
- **Flagged for maintainer:** Integrate with #2875 before live QA. Preserve both session telemetry rows if combining with #2876.
- **Improvement:** Check the second account during Treasury Refresh, Back and legacy Inventory.

## 📤 Run report

- **Did:** Reproduced shared edits with isolated callbacks. **Outcome:** Syntax and 15 mocked cases passed across Treasury, Inventory, Balance and Daily and Work refusals. Includes expired followups. Full suite and live checks outstanding.
- **Shipped:** Branch only via GitHub connector. No checkout or deployment. Unpublished claims cannot be ruled out.
- **Run type:** manual
- **⚑ Owner decisions needed:** Release clearance after game and menu recovery.
- **⚑ Owner manual steps:** Supervise live checks.
- **↪ Next:** Review combined candidate, verify both clients and add to #2838 after merge.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 0 at submission |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |

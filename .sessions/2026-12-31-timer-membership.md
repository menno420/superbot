# 2026-12-31 — Verify membership before creating temporary role timers

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2838 tracks the supervised release.
- **Pointed to but didn’t need:** Migration tooling.
- **Discovered by hand:** Missing timestamps on both snapshots pass the legacy equality check. Matching naive timestamps also lack an exact instant.
- **Decisions made alone:** Reject either case at the existing service boundary. The panel and command already handle this refusal.
- **Flagged for maintainer:** A legacy timer spanning a rejoin has no stored membership generation. Q-0293 remains partial.
- **🛠 Friction → guard:** Supply explicit UTC joins to the valid test cases and cover an unheld role with no reliable join evidence.

## 📤 Run report

- **Did:** Rejected unverified temporary grants in the existing service. [Before the fix](https://github.com/menno420/superbot/actions/runs/52982933920/job/164046282778) both new cases failed and 138 other role cases passed. **Outcome:** implementation complete, release held.
- **Shipped:** Draft #2952 only. No migration or worker release.
- **Run type:** `manual`
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Verify final checks and independent review before requesting supervised release. Keep expiry work in #2884 separate.

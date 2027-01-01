# 2027-01-01 — Role recovery and stale selections

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2838 QA40 and the final two commits of #2982.
- **Pointed to but didn’t need:** Previous fixture cleanup.
- **Discovered by hand:** Missing higher tiers can turn into lower rewards.
- **Decisions made alone:** Isolate failed expiry bookkeeping per timer.
- **Flagged for maintainer:** Unlinked rules require review before rollout.
- **🛠 Friction → guard:** Exercise old menus with a changed set of choices.

## 📤 Run report

Held on #2982. No constituent merge, rollout or enrollment. See the draft
and #2838 for verification and remaining acceptance.

Engineering review at 6cc34cba found no major issue. The draft remains
held for owner review of legacy impact and a fresh release decision.
The QA41 scope is complete. Product acceptance remains partial.

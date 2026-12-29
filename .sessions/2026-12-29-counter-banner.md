# 29 December — Keep the current role menu banner on count refresh

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** A menu can keep its message ID when its banner changes.
- **Pointed to but didn't need:** Database migrations.
- **Discovered by hand:** The editor replaces cards under a stable filename. The count refresh used the attachment list from before the debounce.
- **Decisions made alone:** Fetch only for a configured card missing from the click. Check the saved row again after the network read.
- **Flagged for maintainer:** Live timing check belongs to the release coordinator.
- **Improvement:** Exercise removal and a repost during the extra read.

## 📤 Run report

- **Did:** Fixed the missing and stale banner references on delayed edits. **Outcome:** Four of five new cases failed before the fix. All 28 counter tests passed on a Windows source overlay with local dependencies.
- **Shipped:** Branch only at submission. No database or live changes.
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Review and integrate with the coordinator. During a pending refresh, add and then separately remove a banner on a disposable counted menu. Verify the posted image and total.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 at submission |
| CI-red rounds | 0 at submission |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |

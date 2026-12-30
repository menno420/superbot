# Batch rewards after temporary expiry

> **Status:** `in-progress`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** Both batch callers take a guild member snapshot. A timer can disappear before that snapshot reflects the removal.
- **Pointed to but didn't need:** Production state and account access.
- **Discovered by hand:** On fa5f7126 the time planner and both XP stacking modes planned zero grants for a stale holder after deletion, one with the timer still present and one with fresh membership.
- **Decisions made alone:** Limit fresh reads to members affected within one sweep interval. No persistent entitlement changes.
- **Flagged for maintainer:** A longer gateway delay, a failed read or a later permission or exemption change may require another check.
- **Improvement:** Exercise both batch paths with a delayed gateway event.

## Handoff

- **Did:** Follow-up #2884 to held #2875. No merge or deployment. Windows PowerShell isolated pure planner probe with synthetic data. No live evidence.
- **Run type:** manual
- **⚑ Owner decisions needed:** Release clearance after supervised recovery.
- **⚑ Owner manual steps:** Supervise original game and menu inspection.
- **⚑ Self-initiated:** none
- **↪ Next:** Check disposable temporary expiry followed by a daily role check and opt-in XP import. Confirm both roles and timer rows. Keep #2838 unchanged until release.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | Pending |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |

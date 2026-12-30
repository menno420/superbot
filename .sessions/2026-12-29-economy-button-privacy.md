# 2026-12-29 — Private wallet checks from public Help

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** Public Help and the Economy command share the persistent view.
- **Pointed to but didn't need:** No change to wallet sharing preferences or payout calculations.
- **Discovered by hand:** The overview promised a private check but Balance replaced its source. Opening Work also replaced it on cooldown or with no eligible job.
- **Decisions made alone:** Preserve in-place Balance navigation when the source is already private. Otherwise reply privately. Daily button and job-selection refusals were already private. Explicit prefix game commands remain public.
- **Flagged for maintainer:** Previously shared messages do not change automatically. Check the original live route again after deployment.
- **🛠 Friction → guard:** Three cases reproduced before the change. Pin ordinary and private button delivery and retain the working Daily refusal.

## 📤 Run report

- **Did:** Prevent button-driven wallet checks and Work refusals from editing a shared message. **Outcome:** 126 tests passed in a local Windows overlay. Runtime Ruff and format passed. Full test-file format check flags existing lines outside the change.
- **Shipped:** Branch `codex/qa29-balance` for coordinated integration.
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Verify both audiences from Help, then repeat Daily and Work during cooldown. Check private Overview and Back.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 at submission |
| CI-red rounds | 0 at submission |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |

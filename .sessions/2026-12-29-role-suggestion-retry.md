# 2026-12-29 — Keep suggested roles removable after failed posting

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** Both role adoption and role creation can assign an ID to a draft choice.
- **Pointed to but didn't need:** No change to stored menus.
- **Discovered by hand:** Regression fixtures reproduced both partial role creation and refusal of the final Discord message.
- **Decisions made alone:** Track an individual draft choice through replacement with a local token, outside comparison and serialization.
- **Flagged for maintainer:** Coordinator owns the combined release.
- **Improvement:** Check the retry after removing suggestions as well as the first failure.

## 📤 Run report

- **Did:** Fixed the P2 review finding on #2870. **Outcome:** Both failure cases failed before changes. The Discord builder and dashboard role menu suites in the local overlay passed after the fix, including pending voice-label tests (137 total). Runtime Ruff check and formatting passed.
- **Shipped:** Submitted for coordinated review. No deployment, schema, live setting or provider changes by this worker.
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Verify integration checks and the template editor with ordinary changes. Use fixtures for failure injection.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 at submission |
| CI-red rounds | 0 at submission |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |

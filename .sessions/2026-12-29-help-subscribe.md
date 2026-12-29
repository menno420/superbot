# 2026-12-29 — Find opt-in roles in Help

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** Guide search also calls the task finder normalizer.
- **Pointed to but didn't need:** No schema, AI routing or dashboard changes.
- **Discovered by hand:** Help drops “choose” as filler. “Play” then outweighs the owner’s game-role intent.
- **Decisions made alone:** Normalize narrow member opt-ins to the existing role-menu task. Keep the Manage Roles check and ordinary game searches.
- **Flagged for maintainer:** Coordinator owns review, deployment and supervised retesting. GitHub search covers indexed files, not all unmerged claims.
- **🛠 Friction → guard:** Two observed searches and an opt-in variant failed locally. Added coverage including unavailable staff actions, play, ordinary announcements and compound requests.

## 📤 Run report

- **Did:** Restored discovery of opt-in roles. **Outcome:** 204 focused tests passed across runs in a Windows overlay using the same finder source as main. Two needed the private-panel test helper restored. Runtime lint and formatting passed. Existing pytest style findings remain outside the new cases.
- **Shipped:** Branch `codex/qa29-help-subscribe` for coordinated review.
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Verify announcement subscriptions and game choices as owner and ordinary member after release.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 at submission |
| CI-red rounds | 0 at submission |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |

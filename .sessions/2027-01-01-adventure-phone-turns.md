# 2027-01-01 — Adventure on small screens

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** None.
- **Pointed to but didn’t need:** Deployment changes.
- **Discovered by hand:** An outcome can miss its check while the party completes the adventure. The preview omitted Second Chance. Use the actual class descriptions for ready moves.
- **Decisions made alone:** Preserve resolution and balance. Keep bonus sources, other votes and enemy health on existing events. Older events show the recorded total.
- **Flagged for maintainer:** Hold for worker approval. Narrow text wrapping is an approximation. Live mobile acceptance remains open.
- **🛠 Friction → guard:** Added legacy roll, simultaneous hits, automatic defence, split vote, retry and ending regressions.

## Verification

127 focused tests passed locally. 52 database cases skipped without a database. Ruff passed for the runtime files. Independent review found no blocking issue. Added a lower-of-two retry test and qualified the teamwork allowance for partial attendance. No live play, save conversion or deployment.

## 📤 Run report

- **Did:** Explained rolls, votes, team tasks, attack choices and endings · **Outcome:** partial
- **Shipped:** #3001 held for release
- **Run type:** `manual`
- **⚑ Owner decisions needed:** Worker release after checks
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Check CI, review current game compatibility and verify small screens after authorized release.

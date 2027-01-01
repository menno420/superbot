# 2027-01-01 — Party damage in Adventures

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** None.
- **Pointed to but didn’t need:** Deployment changes.
- **Discovered by hand:** Big hits retained only the largest blow. Story penalties stop at one HP.
- **Decisions made alone:** Keep legacy event fields and add optional amounts. Describe old totals as bounds.
- **Flagged for maintainer:** Live mobile verification remains open.
- **🛠 Friction → guard:** Exercise mixed hits, a defender and capped losses after JSON round trips.

## Verification

Both new cases failed before the change. A live two-player run on the prior release showed split odds and combat context needed work. Report the selected plan's actual odds, show recovery, and keep repeated move details and inventory available privately after round one. All 80 rules tests passed after both changes. Runtime lint and formatting passed. No change to balance or save reader.

## 📤 Run report

- **Did:** Corrected shared damage reports · **Outcome:** partial
- **Shipped:** See linked PR for checks and rollout
- **Run type:** `manual`
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **Self-initiated:** none
- **↪ Next:** Verify multiplayer results after rollout.

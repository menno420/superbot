# 2026-12-30 — Warn administrators about published roles gaining staff powers

> **Status:** `complete`

## Change and verification

Held follow-up on #2892 at be9cf7fb, separate from #2884. Menno chose to keep published choices active. Each observed staff permission gain checks linked menu options and reaction bindings by guild and role ID. The worker sends at most one notice per role update through an enabled audit route with verified administrator-only access. No automatic channels, direct messages, role mutations or new settings.

Private Role Diagnostics also checks current staff permissions, including previously approved powers. It cannot infer when a change happened during downtime. No historical baseline or durable event deduplication. No notice if delivery cannot be verified. Logging disabled or unavailable leaves the private diagnostic available.

Added simulated coverage for multiple posts, extra permissions, untrusted destinations, changed state, disabled logging, diagnostic access and private navigation. Added PostgreSQL coverage for unpublished and uncounted menus. GitHub-only implementation. CI and independent review pending at handoff. No local execution, deployment or supervised evidence.

## Context delta

- **Previous session review:** #2892 protects publication. The owner requested a separate advisory after publication.
- **Needed but not pointed to:** The audit route can include moderators. Check its audience without moderator exceptions.
- **Pointed to but didn't need:** No release slot or UI.
- **Discovered by hand:** An older hub still edited the invoking message for diagnostics.
- **Decisions made alone:** Reuse the staff permission list and show current exposure on demand.
- **Flagged for maintainer:** Recheck privacy with real disposable roles on an authorized release.
- **🛠 Friction → guard:** Exercise a weaker permission added while the strongest stays the same.
- **Grooming and new idea:** Include offline permission changes in the private diagnostic journey.
- **📊 Model:** gpt-6

## 📤 Run report

- **Did:** Added an administrator advisory for published role choices · **Outcome:** partial
- **Shipped:** Draft for coordinator review only
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Coordinator to check CI, review, release clearance and supervised acceptance.

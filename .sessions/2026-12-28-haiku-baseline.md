# 2026-12-28 - Everyday Haiku compatibility

> **Status:** `complete` · review candidate only
> **Run type:** manual
> 📊 Model: GPT-6
> 📍 Venue: supervised Windows session, offline SDK doubles, GitHub and Railway readback

## Previous-session review

Verified main a1e5f34e and held #2760 at 327373cb. Reused the adapter and tool guards independently of migration 142, funding, level preferences and the retirement change. Keep #2740 and #2760 held. Coordinate #2767 before release.

## Context delta

- Needed but not pointed to: aggregation in the usage SQL hides per-request tiers.
- Pointed to but didn't need: no broad estate review.
- Discovered by hand: matching provider-only guild choices discarded explicit task models.
- Decisions made alone: include Project Moon chat, retain separate creative, video, staff and classifier routes.
- Flagged for maintainer: verify worker overrides, account isolation, server pins and live acceptance before claiming a switch.
- Friction → guard: synthetic tests cover terminal stops, identity, matching provider pins, tool grounding and tier separation.

## Run report

- Did: isolated Anthropic defaults and meter fixes. No provider, sharing, billing or schema changes.
- Outcome: 677 focused offline checks passed on initial main, one database integration skipped locally. Check CI on final head.
- Next: owner release decision, then verify the deployed revision, logs, private usage, actual replies and rollback as in the [operator handoff](../docs/operations/ai-operator-handoff.md).

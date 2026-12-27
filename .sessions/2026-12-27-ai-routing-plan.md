# 2026-12-27 — Task routing and a protected AI reserve

> **Status:** `complete`
> **Run type:** manual

- **📊 Model:** gpt-6 · idea/planning
- **📍 Venue:** Windows checkout of c3c944cd and GitHub

## ⟲ Previous-session review

The prior release separated deployment from live behavior. Apply the same discipline
to AI funding. An active API benefit does not establish that a specific worker uses it.
The setup review also makes the final asynchronous boundary important for consent.

## Result

[Plan](../docs/planning/ai-routing-and-budget-2026-12-27.md) records the owner's
reserve goal, aggregated baseline, cost scenarios, retirement path, proposed storage
and routing contracts, verification and rollout. No runtime edits or policy changes.
The cloud implementation is separate from this documentation PR.

## Context delta

- **Needed but not pointed to:** inspect provider overrides alongside default routing.
- **Pointed to but didn't need:** historical feature reviews and unrelated backlogs.
- **Discovered by hand:** portrait and fight checks force models. The meter prices usage
  after the fact. Adding a reservation also creates a new consent race.
- **Decisions made alone:** keep personal billing outside the repository. Treat the
  traffic mix as a testable forecast and preserve existing backlog order.
- **Flagged for maintainer:** confirm production attribution and pilot approval separately.
- **Checks:** reviewed live base, current branches, model documentation and price
  assumptions. See PR checks for the exact submitted revision.

## 💡 Session idea

Show an owner-only dry run of one synthetic task with the selected model, reason,
maximum reserved cost and fallback behavior. Exercise the same resolver without a paid request.

## 📤 Run report

- **Did:** documented the proposed migration and budget controls. **Outcome:** plan recorded
- **Shipped:** #2730, documentation only
- **Run type:** manual
- **⚑ Owner decisions needed:** pilot and paid-call approval before activation
- **⚑ Owner manual steps:** none for this plan
- **⚑ Self-initiated:** none
- **↪ Next:** implement compatibility and reservation tests in the cloud. Keep current runtime routes unchanged until reviewed.

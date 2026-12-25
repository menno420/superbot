# 2026-12-25 - Private member panels and score visibility

> **Status:** in progress
> **Run type:** owner-directed

- Model: OpenAI GPT-6, Windows
- Previous-session review: #2630 and #2632 protected member cards and !balance. Rank images,
  an Inventory target and Economy redraws could still expose private information.
- Session idea: test stale buttons as a different audience after each privacy change.

## Work and handoff

Started at #2634 in a separate checkout from the pending menu redesign. Kept the shared
private launcher, rank providers, existing adventure links and per-server Help preferences.
See [member experience](../docs/operations/member-experience.md) for what changed, OAK design
and the QA matrix. No credential migration. Runtime merge restarts the worker.

## Context delta

- Needed but not pointed to - safe_defer returns true for an already answered interaction.
- Pointed to but unused - no new data table or separate recovery queue.
- Discovered by hand - the old rank combined an earned position with a held balance.
- Improved - check the audience before opening the member panel and use earned values throughout.

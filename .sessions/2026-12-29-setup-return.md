# Session 07 · Returning owners and installation

> **Status:** `complete`
> **Venue:** Cloud checkout, isolated synthetic tests and GitHub only.

## Previous-session review

The 27 December setup work separated saved settings from notification and delivery. Keep its Welcome draft held. The 28 December acceptance guidance distinguishes account history from permissions. Use a genuine first join and an established return.

## Handoff

[Installation audit and two procedures](../docs/audits/setup-return-29.md) · [Draft #2814](https://github.com/menno420/superbot/pull/2814).
Reviewed preflight, apply, retry order, join replay, launcher and public instructions against main 1057a8a and checked sibling claims and PR paths. The scope scan includes this branch and shallow history. No private handoffs or local sessions inspected. No shared defaults, migration, export or role changes. Preserve each session's telemetry row during integration.

Five original setup regressions went red before the fix. Replay and renderer failures reproduced separately. A type check caught a reused progress variable, now fixed. Sandboxed Python thread wake-ups stalled, so the final synthetic suite ran in the cloud runtime with database access unset. Separate private-socket PostgreSQL stopped after testing. No independent review or live acceptance claimed. Revert the PR to undo code and copy. Inspect any previously saved values separately.

## Context delta and next idea

Move the older new-versus-returning test goal to the two executable checklists above. For future review, consider showing “inherited” beside an effective setting before a preset overrides it. No change to global defaults here. Both worker and site paths need release coordination.

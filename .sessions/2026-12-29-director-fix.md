# 2026-12-29 — Bind each Dungeon Master request to its scene

> **Status:** `complete`
> **Run type:** manual

## Arc and checks

The coordinator assigned a separate follow-up to #2823 at 6069798d.
GitHub connector only, no local checkout or live actions. This draft carries
the original changes and supersedes the earlier candidate for review.

The painter supplies the scene that was actually displayed. A delayed job drops
out if that scene has changed. Check again under the budget transaction lock
in case the party moved during the settings or journal reads. No lock spans a
provider request. The original late-result check still applies.

Check the final CI revision. Run the director and menu suites against disposable
PostgreSQL and try a two-player party with the storyteller switched off mid-game.
The operational fallback is the existing switch on a compatible worker. No
downgrade to the old save reader or destructive conversion. See
[adventure recovery](../docs/subsystems/adventure.md#recover-a-running-game-after-disabling-the-director).

## Context delta

- **Needed but not pointed to:** consecutive scenes with menus in both original stories.
- **Pointed to but didn't need:** schema upgrades.
- **Discovered by hand:** the original delayed job knew only the adventure ID.
- **Decisions made alone:** preserve queued choices with the storyteller disabled.
- **Flagged for maintainer:** an already-dispatched request may still complete.
- **🛠 Friction → guard:** pre-read and mid-settings races, save round trips for each story, and a two-member detour with no further calls.
- **📊 Model:** gpt-6

## 📤 Run report

- **Did:** reviewed delayed calls and recovery · **Outcome:** draft for coordinated release
- **Shipped:** candidate on `codex/director-fix-29`
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** coordinator validates release and live acceptance.

# 2026-12-24 — mixed teams

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows)

## Order

Step 5 of `docs/planning/characters-and-skills-plan-2026-12-24.md` (Q-0280): *"yes go ahead"*, on stronger enemies and
obstacles that need a mixed team.

## Done

- `Together` scenes: one task per skill, everybody at the same time.
- Enemies that heal or have scales until somebody finds the answer; a second half with another weak side.
- `services/adventure/levels.py` with Legend; the story `mountain.json`.
- `adventure_sim.py` plays tasks, learned moves and trained players, on all processors.

## Checks

- Thirteen parties, two stories, five combinations of level and training, 100 to 150 runs each.
- Old fights without the new fields go on.

## Context delta

- **Discovered by hand:** the Postgres half of `tests/unit/cogs/test_adventure.py` shares one server id, so the file has
  to stay on one xdist worker (`--dist loadfile`).

## 💡 Session idea

A **hint after a lost fight**: one line that says what its weak side was and which hero has it.

## ⟲ Previous-session review

The skill trees made strong parties win everything on Hard. That was measured then and is answered here.

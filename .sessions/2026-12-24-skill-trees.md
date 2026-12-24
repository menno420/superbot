# 2026-12-24 — skill trees

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows)

## Order

Step 4 of `docs/planning/characters-and-skills-plan-2026-12-24.md` (Q-0280): *"Yes you can start on the skill tree"*.

## Done

- `utils/skill_trees.py`: six trees, 36 skills, points from levels. `learned_skills` (migration 124).
- Twelve learned special moves and four effects that last three rounds, in the shared fight engine.
- Skills count in mining, wood, exploring, fishing, the farm, creatures, wear and learning speed, and in fights and rolls.
- Screens for all trees, one tree, your moves and starting again. Who learned moves chooses in private.

## Checks

- Every learned move measured against every character's move; skills measured in duels and in the last fight of a story.
- Storage on Postgres, two presses at once, an old price, an old screen, a restart in the middle of a fight.

## Context delta

- **Discovered by hand:** a refused press on a discord.py view does not restart its timeout. Opening the private choice
  is therefore a refusal, or somebody could keep a duel waiting for ever.

## ⚑ Self-initiated

Changing character gives all points back when the new one can't pay for them; otherwise head starts could be collected.

## 💡 Session idea

A **practice dummy**: one round against a bot that only stands there, to feel what a new move does.

## ⟲ Previous-session review

The live test found a badly built sentence that tests can't see. The new sentences here put the name first.

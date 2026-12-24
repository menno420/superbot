# 2026-12-24 — one fight engine

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows)

## Order

Step 3 of `docs/planning/characters-and-skills-plan-2026-12-24.md` (Q-0280): *"Start the fight engine. I build one
engine for duels and adventures; skill trees and team obstacles come later"*.

## Done

- `services/fights`: moves, one round, how the bot chooses, a duel, and the words. Pure, for any number per side.
- Duels between members: both choose in secret; equal (leaderboard) or with own gear (wear).
- Duels with the bot and the endless run on the same rules, with your character's own move.
- Adventures: a Trick button, enemies that raise their guard, weak and strong sides.

## Checks

- Perfect play calculated for every pair of moves; 150 to 1500 seeded games per setting for gear, runs and parties.
- Rules, screens, old saved adventures, two presses at once, timeouts.

## Context delta

- **Discovered by hand:** once defending hits back, only defending beat every enemy. Hidden tricks fixed that.

## ⚑ Self-initiated

When both fall in the same round, who had more health before it wins. A real draw was 9% of all duels.

## 💡 Session idea

A **lazy player check** for every new enemy: play it with one button only, and fail when that wins.

## ⟲ Previous-session review

Characters came with stats that duels could not show yet (Magic did nothing there). Its plan named that gap, which
made this step easy to start.

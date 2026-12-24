# 2026-12-24 — characters, stats and the new card

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows)

## Order

Step 2 of `docs/planning/characters-and-skills-plan-2026-12-24.md` (Q-0280): *"Yes thats perfect. Go ahead"*.

## Done

- `utils/characters.py`, `services/character_service.py`, migration 123: five characters, six stats, trained by
  everything that gives game XP. Earlier XP became stats.
- `!characters` to choose, with your own card as that character before you decide. New sprites, drawn in code.
- One picture for `!character` and `!gear`, with stats and unspent points. Shorter words, a Workshop button.
- Adventures: a fifth hero (Wanderer, Improvise), trained stats raise the lowest roll, and playing trains you.
- Points in Mining, Fortune and Crafting count now. They never did.

## Checks

- Rules, storage, the migration (twice), the screens and whole adventures, on memory and on a real Postgres.
- Simulated: party mixes with the new hero.

## Context delta

- **Discovered by hand:** `character_stats` was read by mining for the light only; the loot used gear alone.

## ⚑ Self-initiated

The Mining, Fortune and Crafting repair, because the new stats lean on the same place.

## 💡 Session idea

A **promise check**: for every stat and skill point, play the game with and without it on a seeded die and fail
when nothing changes. It would have caught four dead branches.

## ⟲ Previous-session review

Step 1 repaired Combat alone and called the promise kept. Looking at its three neighbours at once would have
saved a round.

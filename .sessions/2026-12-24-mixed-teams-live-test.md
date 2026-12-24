# 2026-12-24 — mixed teams tested live

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows)

## Order

Test the mixed-team adventure (PR 2581) live, and answer its review.

## Done

- Played The Sleeping Mountain to an ending in the test server, alone.
- Two review findings on PR 2581 were right and are fixed: hitting back on the weak side opens an enemy, and an open
  enemy does not heal in the last open round either.

## Checks

- A test for each of the two; the simulation again: no number moved more than a few percent.

## 💡 Session idea

A **practice party**: heroes played by the bot, so somebody alone can try a scene for four.

## ⟲ Previous-session review

Both mistakes were in rounds that no test looked at: one that defends and one that ends. Tests of an effect that lasts
should walk through all of its rounds.

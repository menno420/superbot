# 2026-12-23 — A price list for paragons

> **Status:** `complete`
> **Run type:** owner-directed fix

- **📊 Model:** claude · opus-5.6 · high · feature
- **📍 Venue:** owner laptop (Windows)

## Done

- "Which paragon is the cheapest", "most expensive paragon" and "how much does a paragon cost" are
  answered with all paragon prices from the game data. They found no facts before.

- Three review points on PR 2535 fixed: the general recipe reaches the named degree (3.91x, not 3.90x),
  a reply to it counts as a Bloons question, and "worth it" or DPS questions no longer get the recipe.

- The AI is told not to add its own comparisons to Bloons numbers. Live it called $1,951,225 "way less"
  than $1,463,419.

## Open

- Hero Dan D'Monke and the number of projectiles per shot are missing from the Bloons data.

## Enders

- **💡 Session idea:** ask every "which X is the cheapest" question for each kind of thing the bot knows.
- **⟲ Previous-session review:** the price of one named paragon was fixed first; the plain question
  without a name was only found by trying more wordings.

## Context delta

- **Discovered by hand:** the router sends "paragon" without a degree to the general answer path.

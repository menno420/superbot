# 2026-12-23 — Dan D'Monke and the real number of projectiles

> **Status:** `complete`
> **Run type:** owner-directed fix

- **📊 Model:** claude · opus-5.6 · high · feature
- **📍 Venue:** owner laptop (Windows)

## Done

- Dan D'Monke is the 18th hero: $650, 20 levels, added in 55.0, with The Masqued Macaque as his other
  form. All from the 58.1 export. "dan" alone is no alias: it is an everyday Dutch word.
- `count` on an attack is now the number in the attack's emission (Tack Zone: 32), or `null` where the
  export states no fixed number. It used to be the number of weapons, so nearly always 1.
- `shots` holds count, damage and speed per attack where all of it could be read; `allDamageKnown`
  marks a tier where that is true for the whole tower. The parser works with allow lists: a model type
  nobody has looked at makes the damage unknown.
- `tower_dps_reply` gives the theoretical maximum for those tiers and keeps the honest answer for the
  rest (burns, critical hits, minions, guns that take turns).
- Checked: the old parser reproduced the committed files exactly; after the change only the new fields
  differ; every single-weapon count matches the raw export.

## Open

- Paragons and heroes have the counts too, but no DPS answer uses them yet.

## Context delta

- **Discovered by hand:** Git Bash rewrites `/Towers/` in `git sparse-checkout set` to a Windows path;
  set `MSYS_NO_PATHCONV=1`.
- A `multiplier` on any zone is shown as a slow on Bloons. Dan's level 15 zone makes wind stronger, so
  the parser stores it as `blowbackMultiplier`.

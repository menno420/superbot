# 2026-12-29 — Finish fights: staffs, bows and robes

> **Status:** `complete`
> **Run type:** owner-directed

📊 Model: claude

## What shipped

- Staffs, bows and robes, five tiers each: craft, buy, equip, see (Gear panel, fight screen, rules).
- `moves.Weapon` in the shared engine. Staff: more of an Attack gets through a guard. Bow: a Trick
  grazes somebody who attacks first. Robe: Defend brings the special move a round closer.
- Duel pacing: gear no longer changes how long a duel takes.
- `tools/game_sim/fight_sim.py`: perfect play worked out from the real rules, then measured.
- New fight lines; the bot plays a mix that fits its weapon. Draft PR #2820, held.
- Measured (bronze, silver, diamond): 69–74 of 435 pairs are outside 40–60%, mostly Healer over
  Warrior and Scout over Mage. With the same character on both sides one pair is outside: bronze
  Warrior bow+robe over staff+chestplate, just above 60%.
- `check_quality.py --full` and `check_architecture.py --mode strict`: exit 0.

## Findings

- Before this change, gear on both sides broke character balance: Warrior against Healer 38% bare,
  3% in full diamond. Longer fights made Mend (a share of health) stronger every tier.
- The engine docstring said the best mix is 47/28/25; the shipped numbers give about 43/35/22.

## Decisions made alone

- Duels scale both hits back to the length of a duel without gear. It moves gear values a little:
  diamond against no gear 7% → 9% for the weaker side.
- Healer against Warrior stays outside 40–60, as it is without gear.
- Equip Best keeps a worn metal weapon, staff, bow or robe.
- Recipes live in `disbot/data/json/recipes.json`, one file outside the listed ones.

## Known limits

- The character picture draws a sword for a staff or bow and a chestplate for a robe.
  `utils/character_render.py` belongs to `claude/hero-record`: it needs the three families.
- Nothing was tried on Discord.
- Learned skill moves are left out of the simulator.

## 🛠 Friction → guard

A balance break shipped unseen because nothing measured geared characters. Guard: a test that
gear on both sides keeps a duel's length, and the simulator is now in the repo.

## ⟲ Previous-session review

The 2026-12-24 fight sessions chose numbers by calculating them, which was right, but did not commit
the scripts and never measured two geared characters. Improvement: a session that picks game numbers
commits the simulator that picked them.

## 💡 Session idea

`fight_sim.py check`: a short subset of pairs (worked out, not measured) as a CI test, so a number
change that pushes a build outside 40–60 turns red.

## Context delta

- **Needed but not pointed to:** `utils/character_render.py` maps gear to pictures by slot.
- **Pointed to but didn't need:** migrations.
- **Discovered by hand:** adventures never read gear, so duel rules can change without them.

## 📤 Run report

- **Shipped:** staffs, bows, robes and a fight simulator (PR #2820, draft, `do-not-automerge`).
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** release #2820 with the other held PRs.
- **⚑ Self-initiated:** duel pacing, which fixes the geared Healer break found while measuring.

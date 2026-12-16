# 2026-12-16 — BTD6: game-data prices for heroes/paragons + paragon/map question routing

> **Status:** `complete`
> **Run type:** data fix + runtime bugfix · owner-directed (live, 2026-12-16)

- **📊 Model:** opus-5 · medium · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXV7U9XZcG5PnQZsa9j](https://claude.ai/code/session_01QRypXV7U9XZcG5PnQZsa9j) · "Fleet manager and superbot data update"

## Previous-session review

sb #2470 (same session, earlier) refreshed the data to v58.1 and was verified live
(auto-seed synced 77 blobs). What it missed: it re-synced tower costs only, so three
paragon prices (Navarch, Master Builder, B.O.M.B.) and three hero prices (Ezili,
Etienne, Corvus) still disagreed with the dump; and its probe pass never asked a
paragon-cost or single-map question, which is how both routing misses survived.

## Order

Owner, live, after sb #2470: "use the game data prices and fix the routing too".
About to: set hero/paragon prices to the v58.1 game data, and route "<tower> paragon
cost" and single-map questions to BTD6 grounding.

## What was done

- **Prices from the dump** (Btd6ModHelper/btd6-game-data @ 58.1): heroes Ezili
  600→550, Etienne 850→650, Corvus 1025→1325 (hero TowerModel.cost); paragons
  B.O.M.B. 600k→650k, Master Builder 650k→600k (the two were swapped), Navarch
  500k→550k (paragon UpgradeModel cost) — in the paragon files, the tower stats
  `paragon_cost`, and `paragon_math.PARAGONS`. Every other hero/paragon price and
  every paragon xp already agreed.
- **Routing** (`ai_task_router`): `_looks_like_paragon_question` — "paragon" plus a
  paragon that `resolve_paragon` finds ("ace/sniper/sub paragon cost" used short
  aliases the entity matcher drops); `_looks_like_named_map_question` — a map name
  next to "map", or with a map-property word (water/land/removables/difficulty…).
  "a paragon of virtue", "map this json", "the map of the logs in my server" stay
  general.
- **Grounding** (`btd6_context_service`): single-map questions resolved the map but
  grounded nothing — map facts came only from the live fact store, which has no
  `btd6_map` rows. Added a fixture pass: difficulty, water, removables, notes.
  Codex round 1 (P2): a blank `removables` is "no data", not "none" — the line now
  says "not recorded in the dataset (unknown)" instead of asserting none.
- Tests: `test_btd6_prices_routing.py` (19); three tie/price pins moved to the new
  genuine ties (Adora = Psi $1,000; Magus Perfectus = S.P.I.D.E.R. $800k) and
  B.O.M.B. 650k.

## Verification

- `scripts/btd6_probe.py --route`: ace/sniper paragon cost → btd6.answer with the
  paragon price fact; cubism / ship capture / ascent → btd6.answer with the map
  line (Cubism `hasWater: true` confirmed in `Maps/Beginner/Cubism.json`).
- `check_quality.py --full`: 13,935 passed · `check_architecture.py --mode strict`: 0.
- Codex: round 1 one P2 (fixed), round 2 clean at `7492a18`.
- Deploy note: `towers.json` stays at 58.1, so boot auto-seed will not re-sync the
  postgres store — the price edits need `!btd6ops seed-data` (or show as content
  drift in the boot log).

## 💡 Session idea

The probe script could carry a fixed "question battery" (one per entity kind:
tower, hero, paragon-cost, map, MK, round) run after every data refresh, so a
routing miss in a whole question class shows up before the owner finds it live.

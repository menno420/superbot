# 2026-12-16 — BTD6: the bot states its live data version; newest towers/heroes from dump history

> **Status:** `complete`
> **Run type:** runtime bugfix · owner-directed (live, 2026-12-16)

- **📊 Model:** opus-5 · medium · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXV7U9XZcG5PnQZsa9j](https://claude.ai/code/session_01QRypXV7U9XZcG5PnQZsa9j) · "Fleet manager and superbot data update"

## Previous-session review

sb #2471 (same session) fixed prices and paragon/map routing and was verified live.
Its probe battery still had no version question, so the gap below survived it.

## Order

Owner live-test screenshot: "which btd version are you on now? name the newest towers"
→ "the exact version label isn't exposed to me in a way I can cite", and Beast Handler
named as newest. Owner: "previously the bot would always be able to answer with the
current version … it could state which version was currently live on the bot".

## What was done

- Cause: the game version reached the prompt only through the knowledge-block
  catalog, gated on phrases like "list all" / "what towers"; "name the newest
  towers" matched none. No fact carried release order at all.
- `btd6_context_service._version_facts`: on any version / update / patch / newest /
  latest cue, a `[btd6_version]` fact states the data's game version (58.1), plus
  the newest towers (and heroes, when asked) in release order.
- Release order is measured, not recalled: `added_in` = first Btd6ModHelper
  game-data dump containing the entity (full history, 38 dumps, 38.3 → 58.1):
  Bloonscrapper 58.0, Skywarden 56.0, Desperado 49.0, Mermonkey 44.0; Silas 50.0,
  Rosalia 43.0, Corvus 40.0. Blank = already in the 38.3 dump (Beast Handler).
  Optional field on `TowerEntry`/`HeroEntry`.
- Tests: `test_btd6_version_facts.py` (7).
- Codex round 1 (P2): the CSV catalog importer would drop `added_in` on regeneration;
  `_carry_added_in` now keeps it from the existing catalogs (+1 importer test).

## Verification

- Probe: the owner's exact question, "what version is btd6 on", "what is the newest
  hero" → `[btd6_version]` facts with 58.1 and the order above.
- `check_quality.py --full`: 13,943 passed · `check_architecture.py --mode strict`: 0.
- Codex: round 1 one P2 (fixed), round 2 clean at `5d43ccf`.
- Deploy: towers.json/heroes.json change at the same game version → needs
  `!btd6ops seed-data` for the `added_in` field to reach the postgres store; the
  version fact itself works without it.

## 💡 Session idea

Add a version question to the post-refresh probe battery suggested in the
prices-routing card — "what version are you on" is the cheapest canary that the
store and the prompt agree.

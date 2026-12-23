# 2026-12-23 — Round answers: money between rounds, and which round has what

> **Status:** `complete`
> **Run type:** owner-directed fix

- **📊 Model:** claude · opus-5.6 · high · bugfix
- **📍 Venue:** owner laptop (Windows)

## Done

- Money of a round or a stretch of rounds is a fixed answer, with Hard, Impoppable, CHIMPS, Alternate
  Bloons Rounds, Half Cash and Double Cash worked in. "Can I afford X by round N" too.
- "First BFB", "which rounds have camo leads" and "what is on round 63" are fixed answers.
- Six wrong round descriptions and one wrong fact line corrected (BUG-0034).
- The live question list with every result is in `docs/btd6/qa-accuracy-corpus-2026-06-27.md`.

## Open

- Live check after the deploy.

## Enders

- **💡 Session idea:** compare every other written description (towers, heroes, maps) with its own data,
  the way the new test does for rounds.
- **⟲ Previous-session review:** the wide live round asked about rounds only twice, so a wrong "first
  appears" fact survived it. The owner found it by watching.

## Context delta

- **Discovered by hand:** facts handed to the model can be wrong in words while the data is right.

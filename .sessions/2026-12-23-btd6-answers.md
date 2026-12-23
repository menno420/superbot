# 2026-12-23 — Bloons answers: farm income and the review log

> **Status:** `complete`
> **Run type:** owner-directed fix

- **📊 Model:** claude · opus-5.6 · high · fix
- **📍 Venue:** owner laptop (Windows)

## Done

- Banana Farm income: bunch counts imported for all 64 crosspaths, summed by code, with cost, payback
  time, banks with interest, several farms and a stretch of rounds.
- Fixed answers for alphabetical lists, paragon requirements, boss crossing time and DDTs.
- Routing: 40 of 93 ordinary player questions used to miss the Bloons data, now 4.
- Boss crossing time in the estimator was 25 times too short. Thrive relic text corrected.
- The 31 entries of the review log judged; table in `docs/btd6/qa-accuracy-corpus-2026-06-27.md`.
- `scripts/ai_review_triage.py` no longer calls a correction the right answer.

## Open

- The live question set in Discord and the list of features to switch on by default.
- The damage data counts one projectile per attack, so DPS per upgrade stays unanswered.
- `!aireview` commands are refused in the review channel, while each entry says to use one there.

## Enders

- **💡 Session idea:** import the number of projectiles per attack from the game export; it would make
  DPS answers, and the estimator, honest.
- **⟲ Previous-session review:** it left an exact lead (no field for bananas per round), which saved the
  search. It did not say commands are refused in the review channel; a handoff should name the channel
  a command works in.

## Context delta

- **Discovered by hand:** speeds in the game export share one scale on which a red bloon is 25.

# 2027-01-01 — Adventure imagination: AI workshop, written actions, stories

> **Status:** `complete`
> **📊 Model:** Claude

## Context delta

- **Needed but not pointed to:** the partner branch's `proposal.py`, `workshop.py` and `encounter.py` (the shapes my replies must fit), `listener.py` for where typed text is limited to menu choices.
- **Pointed to but didn't need:** live Discord, database, Railway, any model.
- **Decisions made alone (experimental, owner can change):** one effect per written action unless `allowed.max_effects` says more; `innate` powers only for an entity that lists them; a draft with `hero` and `allocation` is treated as a workshop sheet; one story shape (three items, one enemy, three endings).
- **Flagged for maintainer:** draft PR stays held with `do-not-automerge`. Wiring, a model run and any release need separate approval.

## 📤 Run report

**Did:** built `services/adventure/imagination/` (`propose(request, *, generate)`) with tests, fixtures, a walkthrough and a guide. Nothing imports it from the bot. Fixed the findings of two independent reviews (reliability, and game/player).

**Outcome:** deterministic checks pass on the final code: full suite 21098 passed, 547 skipped; ruff, mypy, strict architecture (known warnings only), consistency, docs. Combined with `codex/adventure-foundation-night` at `ee1b43b4` in a throwaway checkout: 282 focused tests pass, and its three-turn escape, interview and review run through this package with scripted answers.

⚑ Model quality is unverified: no model was called.
⚑ Their `tools/game_sim/adventure_partner.py` fails against this package: its fake builds model output from reply fields only. The fix is in the PR description, on their side.
⚑ Fixed code sentences are English, so Dutch players see mixed text.
⚑ No `@codex` review requested (the task ruled out spending credits).

## 💡 Session idea

Have the partner's smoke test build its fake answer from the prompt's schema keys through one shared helper here (`Fake`), so a schema change breaks loudly in one place.

## ⟲ Previous-session review

The 2026-12-31 recovery session kept a clear "Not verified" line; this one copies that. It could have named the command for its 1072-test run.
